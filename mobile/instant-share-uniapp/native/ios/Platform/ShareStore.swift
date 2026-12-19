// Purpose: Stage provider-owned files and expose only bounded previews and opaque handles.
// Author: GPT-5 (Codex)
// Created: 2026-12-09

import Foundation
import ImageIO
import UniformTypeIdentifiers
import UIKit

@MainActor
final class ShareStore {
    private let root: URL
    private var files: [String: URL] = [:]
    private(set) var inbox: [OutboundPayload] = []
    var links: [String] = []
    var entryError = ""

    init(root: URL = FileManager.default.temporaryDirectory.appendingPathComponent("snapget-staging")) throws {
        self.root = root
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        // A separate process directory prevents the app and extension from deleting each other's files.
        let stale = Date().addingTimeInterval(-24 * 3600)
        for url in (try? FileManager.default.contentsOfDirectory(at: root, includingPropertiesForKeys: [.contentModificationDateKey])) ?? [] {
            if let date = try? url.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate,
               date < stale { try? FileManager.default.removeItem(at: url) }
        }
    }

    func allocate(filename: String) throws -> (String, URL) {
        let handle = UUID().uuidString
        let folder = root.appendingPathComponent(handle, isDirectory: true)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let sourceName = URL(fileURLWithPath: filename).lastPathComponent
        let safeName = String(sourceName.drop(while: { $0 == "." }))
        let url = folder.appendingPathComponent(safeName.isEmpty || [".", "..", "/"].contains(safeName) ? "file" : safeName)
        files[handle] = url
        return (handle, url)
    }

    func file(_ handle: String) throws -> URL {
        guard let url = files[handle], FileManager.default.fileExists(atPath: url.path) else {
            throw NativeFailure(message: "The temporary file is no longer available. Choose it again.")
        }
        return url
    }

    func remove(_ handle: String) {
        guard let url = files.removeValue(forKey: handle) else { return }
        try? FileManager.default.removeItem(at: url.deletingLastPathComponent())
    }

    func dismiss(_ id: String) {
        guard let payload = inbox.first(where: { $0.id == id }) else { return }
        payload.attachments.forEach { remove($0.handle) }
        inbox.removeAll { $0.id == id }
        entryError = ""
    }

    @discardableResult
    func accept(_ envelopes: [InstantSharePayloadEnvelope]) throws -> Bool {
        guard !envelopes.isEmpty else { return false }
        defer { InstantSharePayloadExtractor.removeTemporaryFiles(envelopes.compactMap(\.fileURL)) }
        guard inbox.isEmpty else {
            throw NativeFailure(message: "Remove the pending item before choosing another.")
        }
        let attachments = envelopes.filter { $0.fileURL != nil }
        guard (attachments.isEmpty ? envelopes.count : attachments.count) == 1 else {
            throw NativeFailure(message: "You can share one item at a time. Choose a single item.")
        }
        var staged: [OutboundFile] = []
        do {
            if !attachments.isEmpty {
                for envelope in attachments {
                    guard let source = envelope.fileURL else { continue }
                    let (handle, destination) = try allocate(filename: envelope.filename ?? source.lastPathComponent)
                    do {
                        let scoped = source.startAccessingSecurityScopedResource()
                        defer { if scoped { source.stopAccessingSecurityScopedResource() } }
                        guard try source.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile == true else {
                            throw NativeFailure(message: "Choose a file to share. Folders are unsupported.")
                        }
                        try FileManager.default.copyItem(at: source, to: destination)
                        let size = try destination.resourceValues(forKeys: [.fileSizeKey]).fileSize ?? 0
                        let mime = envelope.contentType ?? UTType(filenameExtension: destination.pathExtension)?.preferredMIMEType ?? "application/octet-stream"
                        var file = OutboundFile(handle: handle, filename: destination.lastPathComponent,
                            contentType: mime, sizeBytes: Int64(size))
                        if mime.hasPrefix("image/") { file.previewUrl = thumbnail(destination) }
                        if mime.hasPrefix("text/") || ["json", "xml", "csv", "md", "log", "yaml", "yml"].contains(destination.pathExtension.lowercased()) {
                            let input = try FileHandle(forReadingFrom: destination)
                            defer { try? input.close() }
                            file.previewText = String(decoding: try input.read(upToCount: 8192) ?? Data(), as: UTF8.self)
                        }
                        staged.append(file)
                    } catch {
                        remove(handle)
                        throw error
                    }
                }
                let imageOnly = attachments.allSatisfy { $0.payloadType == .image }
                inbox.append(OutboundPayload(id: UUID().uuidString, type: imageOnly ? "image" : "file",
                    images: imageOnly ? staged : nil, files: imageOnly ? nil : staged,
                    ignored: envelopes.count - attachments.count))
            } else {
                let text = envelopes.compactMap(\.textContent).joined(separator: "\n")
                guard !text.isEmpty else { throw NativeFailure(message: "No content to share.") }
                let isLink = envelopes.count == 1 && envelopes[0].payloadType == .link
                inbox.append(OutboundPayload(id: UUID().uuidString, type: isLink ? "link" : "text", text: text))
            }
        } catch {
            staged.forEach { remove($0.handle) }
            throw error
        }
        entryError = ""
        return true
    }

    func preview(_ handle: String) throws -> String {
        guard let result = thumbnail(try file(handle)) else { throw NativeFailure(message: "Could not preview this image.") }
        return result
    }

    private func thumbnail(_ url: URL) -> String? {
        guard let source = CGImageSourceCreateWithURL(url as CFURL, nil),
              let image = CGImageSourceCreateThumbnailAtIndex(source, 0, [
                kCGImageSourceCreateThumbnailFromImageAlways: true,
                kCGImageSourceThumbnailMaxPixelSize: 720,
                kCGImageSourceCreateThumbnailWithTransform: true,
              ] as CFDictionary), let data = UIImage(cgImage: image).jpegData(compressionQuality: 0.75) else { return nil }
        return "data:image/jpeg;base64,\(data.base64EncodedString())"
    }
}
