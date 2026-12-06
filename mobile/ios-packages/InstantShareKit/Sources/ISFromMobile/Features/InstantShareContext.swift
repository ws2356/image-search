//
//  InstantShareContext.swift
//  ISFromMobile
//
//  Shared state struct used across TCA features via @Shared / @SharedReader.
//  Replaces InstantShareService's state ownership (sessionId, targetDevice,
//  sharedItems, isLoadingSharedItems).
//
import ComposableArchitecture
import Foundation

struct InstantShareContext: Equatable {
    var sessionId: String = UUID().uuidString.lowercased()
    var targetDevice: InstantShareDiscoveredPC? = nil
    var sharedItems: SharedItems = .text("")
    var isLoadingSharedItems: Bool = false
}

enum SharedItems: Equatable {
    case text(String)
    case link(String)
    case images([SharedImage])
    case files([SharedFile])

    var payloadClass: String {
        switch self {
        case .text: return InstantSharePayloadClass.text.rawValue
        case .link: return InstantSharePayloadClass.link.rawValue
        case .images: return InstantSharePayloadClass.image.rawValue
        case .files: return InstantSharePayloadClass.file.rawValue
        }
    }

    var targetIntent: String {
        switch self {
        case .text, .link: return "clipboard_only"
        case .images, .files: return "clipboard_or_file"
        }
    }

    var isEmpty: Bool {
        switch self {
        case .text(let text), .link(let text): return text.isEmpty
        case .images(let images): return images.isEmpty
        case .files(let files): return files.isEmpty
        }
    }

    var fileURLs: [URL] {
        switch self {
        case .images(let images): return images.map(\.fileURL)
        case .files(let files): return files.map(\.fileURL)
        case .text, .link: return []
        }
    }

#if os(iOS)
    init(envelopes: [InstantSharePayloadEnvelope]) throws {
        let attachments = envelopes.filter { [.image, .video, .file].contains($0.payloadType) }
        if !attachments.isEmpty {
            let files = try attachments.map { envelope in
                guard let url = envelope.fileURL else {
                    throw InstantSharePayloadExtractorError.unreadableContent("Missing attachment file")
                }
                return SharedFile(
                    fileURL: url,
                    filename: envelope.filename ?? url.lastPathComponent,
                    contentType: envelope.contentType ?? "application/octet-stream",
                    fileSizeBytes: envelope.fileSizeBytes
                )
            }
            // Mixed attachments use one file batch so videos cannot disappear behind a preview or caption.
            if attachments.allSatisfy({ $0.payloadType == .image }) {
                self = .images(files.map {
                    SharedImage(fileURL: $0.fileURL, filename: $0.filename, contentType: $0.contentType)
                })
            } else {
                self = .files(files)
            }
        } else if let link = envelopes.first(where: { $0.payloadType == .link })?.textContent, !link.isEmpty {
            self = .link(link)
        } else if let text = envelopes.first(where: { $0.payloadType == .text })?.textContent, !text.isEmpty {
            self = .text(text)
        } else {
            throw InstantSharePayloadExtractorError.noSupportedItems
        }
    }
#endif
}

struct SharedImage: Equatable {
    let fileURL: URL
    let filename: String
    let contentType: String
}

struct SharedFile: Equatable {
    let fileURL: URL
    let filename: String
    let contentType: String
    var fileSizeBytes: Int64? = nil
}

extension SharedReaderKey where Self == InMemoryKey<InstantShareContext>.Default {
    static var instantShareContext: Self {
        Self[.inMemory("instantShareContext"), default: InstantShareContext()]
    }
}
