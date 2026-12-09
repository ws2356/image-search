import Foundation
#if canImport(UIKit)
import UIKit
#endif
import UniformTypeIdentifiers

#if canImport(UIKit)
public enum InstantSharePayloadType: String, Codable, Sendable {
    case text
    case link
    case image
    case video
    case file
}

public struct InstantSharePayloadEnvelope: Codable, Sendable {
    public let payloadType: InstantSharePayloadType
    public let textContent: String?
    public let fileURL: URL?
    public let filename: String?
    public let contentType: String?
    public let fileSizeBytes: Int64?

    public var targetIntent: String {
        switch payloadType {
        case .text, .link: return "clipboard_only"
        case .image, .video, .file: return "clipboard_or_file"
        }
    }
}

enum InstantSharePayloadExtractorError: Error, LocalizedError {
    case noSupportedItems
    case unreadableContent(String)
    case unsupportedType(String)
    case batchSizeExceeded(limit: Int)

    var errorDescription: String? {
        switch self {
        case .noSupportedItems:
            return "No supported content was found in the share."
        case .unreadableContent(let reason):
            return "Unable to read shared content: \(reason)"
        case .unsupportedType(let type):
            return "This content type is not supported for instant sharing: \(type)"
        case .batchSizeExceeded(let limit):
            return "Cannot share more than \(limit) items at once."
        }
    }
}

@MainActor
struct InstantSharePayloadExtractor {
    static let maxBatchSize = 10

    static let supportedTextTypes: Set<String> = [
        UTType.plainText.identifier,
        UTType.utf8PlainText.identifier,
    ]

    static let supportedLinkTypes: Set<String> = [
        UTType.url.identifier,
    ]

    static let supportedImageTypes: Set<String> = [
        UTType.image.identifier,
        UTType.jpeg.identifier,
        UTType.png.identifier,
        UTType.heic.identifier,
        UTType.webP.identifier,
    ]

    static let supportedVideoTypes: Set<String> = [
        UTType.movie.identifier,
        UTType.video.identifier,
        UTType.mpeg4Movie.identifier,
        UTType.quickTimeMovie.identifier,
    ]

    static func classify(typeIdentifier: String) -> InstantSharePayloadType? {
        if supportedTextTypes.contains(typeIdentifier) { return .text }
        if supportedLinkTypes.contains(typeIdentifier) { return .link }
        if supportedImageTypes.contains(typeIdentifier) { return .image }
        if supportedVideoTypes.contains(typeIdentifier) { return .video }
        if let type = UTType(typeIdentifier) {
            if type.conforms(to: .movie) || type.conforms(to: .video) { return .video }
            if type.conforms(to: .image) { return .image }
            if type.conforms(to: .data) { return .file }
        }
        return nil
    }

    static func extract(from extensionItems: [NSExtensionItem]) async throws -> [InstantSharePayloadEnvelope] {
        var envelopes: [InstantSharePayloadEnvelope] = []
        var succeeded = false
        defer {
            if !succeeded { removeTemporaryFiles(envelopes.compactMap(\.fileURL)) }
        }
        for item in extensionItems {
            guard let attachments = item.attachments else { continue }
            for provider in attachments {
                try Task.checkCancellation()
                // Photos may offer captions, URLs, or previews alongside the original video.
                if let videoEnvelope = try await extractMedia(from: provider, preferredType: .video) {
                    envelopes.append(videoEnvelope)
                    continue
                }
                if let imageEnvelope = try await extractMedia(from: provider, preferredType: .image) {
                    envelopes.append(imageEnvelope)
                    continue
                }
                if let linkEnvelope = try await extractLink(from: provider) {
                    envelopes.append(linkEnvelope)
                    continue
                }
                if let textEnvelope = try await extractText(from: provider) {
                    envelopes.append(textEnvelope)
                    continue
                }
                if let fileEnvelope = try await extractFile(from: provider) {
                    envelopes.append(fileEnvelope)
                }
            }
        }
        guard !envelopes.isEmpty else {
            throw InstantSharePayloadExtractorError.noSupportedItems
        }
        let attachmentCount = envelopes.filter { $0.fileURL != nil }.count
        guard (attachmentCount == 0 ? envelopes.count : attachmentCount) <= Self.maxBatchSize else {
            throw InstantSharePayloadExtractorError.batchSizeExceeded(limit: Self.maxBatchSize)
        }
        try Task.checkCancellation()
        succeeded = true
        return envelopes
    }

    nonisolated static func removeTemporaryFiles(_ urls: [URL]) {
        let temporaryDirectory = FileManager.default.temporaryDirectory.standardizedFileURL
        for url in urls {
            let directory = url.deletingLastPathComponent().standardizedFileURL
            guard directory.deletingLastPathComponent() == temporaryDirectory,
                  directory.lastPathComponent.hasPrefix("snapget-") else { continue }
            try? FileManager.default.removeItem(at: directory)
        }
    }

    private static func loadItem(provider: NSItemProvider, typeIdentifier: String) async throws -> Any {
        try await withCheckedThrowingContinuation { continuation in
            provider.loadItem(forTypeIdentifier: typeIdentifier, options: nil) { item, error in
                if let error = error {
                    continuation.resume(throwing: error)
                } else if let url = item as? URL, url.isFileURL {
                    // Provider-owned URLs may expire as soon as this callback returns.
                    do {
                        continuation.resume(returning: try copySharedFile(url))
                    } catch {
                        continuation.resume(throwing: error)
                    }
                } else if let item = item {
                    nonisolated(unsafe) let unsafeItem = item as Any
                    continuation.resume(returning: unsafeItem)
                } else {
                    continuation.resume(throwing: InstantSharePayloadExtractorError.unreadableContent("loadItem returned nil"))
                }
            }
        }
    }

    private static func loadFile(provider: NSItemProvider, typeIdentifier: String) async throws -> URL {
        try await withCheckedThrowingContinuation { continuation in
            provider.loadFileRepresentation(forTypeIdentifier: typeIdentifier) { url, error in
                if let error = error {
                    continuation.resume(throwing: error)
                } else if let url = url {
                    do {
                        let tempURL = try copySharedFile(url)
                        continuation.resume(returning: tempURL)
                    } catch {
                        continuation.resume(throwing: InstantSharePayloadExtractorError.unreadableContent(
                            "Failed to copy shared file: \(error.localizedDescription)"
                        ))
                    }
                } else {
                    continuation.resume(throwing: InstantSharePayloadExtractorError.unreadableContent(
                        "loadFileRepresentation returned nil"
                    ))
                }
            }
        }
    }

    private static nonisolated func copySharedFile(_ url: URL) throws -> URL {
        let destination = try temporaryFileURL(filename: url.lastPathComponent)
        let scoped = url.startAccessingSecurityScopedResource()
        defer {
            if scoped { url.stopAccessingSecurityScopedResource() }
        }
        do {
            try FileManager.default.copyItem(at: url, to: destination)
            return destination
        } catch {
            removeTemporaryFiles([destination])
            throw error
        }
    }

    private nonisolated static func temporaryFileURL(filename: String) throws -> URL {
        let directory = FileManager.default.temporaryDirectory
            .appendingPathComponent("snapget-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        return directory.appendingPathComponent(filename)
    }

    private nonisolated static func writeTemporaryFile(_ data: Data, filename: String) throws -> URL {
        let url = try temporaryFileURL(filename: filename)
        do {
            try data.write(to: url)
            return url
        } catch {
            removeTemporaryFiles([url])
            throw error
        }
    }

    private static func extractText(from provider: NSItemProvider) async throws -> InstantSharePayloadEnvelope? {
        let matchingType = supportedTextTypes.first { provider.hasItemConformingToTypeIdentifier($0) }
        guard let typeIdentifier = matchingType else { return nil }

        let result = try await loadItem(provider: provider, typeIdentifier: typeIdentifier)
        let text: String
        if let string = result as? String {
            text = string
        } else if let url = result as? URL, url.isFileURL {
            return try fileEnvelope(at: url)
        } else if let url = result as? URL {
            text = url.absoluteString
        } else if let data = result as? Data, let decoded = String(data: data, encoding: .utf8) {
            text = decoded
        } else {
            throw InstantSharePayloadExtractorError.unreadableContent("text provider returned unexpected type")
        }
        return InstantSharePayloadEnvelope(
            payloadType: .text,
            textContent: text,
            fileURL: nil,
            filename: nil,
            contentType: "text/plain",
            fileSizeBytes: Int64(text.utf8.count)
        )
    }

    private static func extractLink(from provider: NSItemProvider) async throws -> InstantSharePayloadEnvelope? {
        let matchingType = supportedLinkTypes.first { provider.hasItemConformingToTypeIdentifier($0) }
        guard let typeIdentifier = matchingType else { return nil }

        let result = try await loadItem(provider: provider, typeIdentifier: typeIdentifier)
        let urlString: String
        if let url = result as? URL, url.isFileURL {
            return try fileEnvelope(at: url)
        } else if let url = result as? URL {
            urlString = url.absoluteString
        } else if let string = result as? String {
            urlString = string
        } else {
            throw InstantSharePayloadExtractorError.unreadableContent("link provider returned unexpected type")
        }
        return InstantSharePayloadEnvelope(
            payloadType: .link,
            textContent: urlString,
            fileURL: nil,
            filename: nil,
            contentType: "text/uri-list",
            fileSizeBytes: Int64(urlString.utf8.count)
        )
    }

    private static func extractMedia(
        from provider: NSItemProvider,
        preferredType: InstantSharePayloadType
    ) async throws -> InstantSharePayloadEnvelope? {
        let matchingType = provider.registeredTypeIdentifiers.first {
            classify(typeIdentifier: $0) == preferredType
        }
        guard let typeIdentifier = matchingType else { return nil }

        let fileURL: URL
        do {
            fileURL = try await loadFile(provider: provider, typeIdentifier: typeIdentifier)
        } catch {
            let result = try await loadItem(provider: provider, typeIdentifier: typeIdentifier)
            if let url = result as? URL {
                fileURL = url
            } else if let data = result as? Data {
                let ext = UTType(typeIdentifier)?.preferredFilenameExtension
                    ?? (preferredType == .image ? "jpg" : "mp4")
                fileURL = try writeTemporaryFile(data, filename: "share.\(ext)")
            } else if let image = result as? UIImage, let data = image.pngData() {
                fileURL = try writeTemporaryFile(data, filename: "share.png")
            } else {
                throw InstantSharePayloadExtractorError.unreadableContent("media provider returned unexpected type")
            }
        }

        return try fileEnvelope(at: fileURL, payloadType: preferredType, typeIdentifier: typeIdentifier)
    }

    private static func extractFile(from provider: NSItemProvider) async throws -> InstantSharePayloadEnvelope? {
        guard let typeIdentifier = provider.registeredTypeIdentifiers.first(where: {
            UTType($0)?.conforms(to: .data) == true
        }) else { return nil }

        let url: URL
        do {
            url = try await loadFile(provider: provider, typeIdentifier: typeIdentifier)
        } catch {
            let result = try await loadItem(provider: provider, typeIdentifier: typeIdentifier)
            if let fallbackURL = result as? URL, fallbackURL.isFileURL {
                url = fallbackURL
            } else if let data = result as? Data {
                let ext = UTType(typeIdentifier)?.preferredFilenameExtension ?? "bin"
                let filename = provider.suggestedName.map { URL(fileURLWithPath: $0).lastPathComponent }
                    ?? "share.\(ext)"
                url = try writeTemporaryFile(data, filename: filename)
            } else {
                throw InstantSharePayloadExtractorError.unreadableContent("file provider returned unexpected type")
            }
        }

        return try fileEnvelope(at: url, typeIdentifier: typeIdentifier)
    }

    private static func fileEnvelope(
        at url: URL,
        payloadType: InstantSharePayloadType = .file,
        typeIdentifier: String? = nil
    ) throws -> InstantSharePayloadEnvelope {
        let attributes: [FileAttributeKey: Any]
        do {
            attributes = try FileManager.default.attributesOfItem(atPath: url.path)
        } catch {
            removeTemporaryFiles([url])
            throw error
        }
        let fileSize = (attributes[.size] as? NSNumber)?.int64Value ?? 0

        return InstantSharePayloadEnvelope(
            payloadType: payloadType,
            textContent: nil,
            fileURL: url,
            filename: url.lastPathComponent,
            contentType: UTType(filenameExtension: url.pathExtension)?.preferredMIMEType
                ?? typeIdentifier.flatMap { UTType($0)?.preferredMIMEType }
                ?? "application/octet-stream",
            fileSizeBytes: fileSize
        )
    }
}
#endif
