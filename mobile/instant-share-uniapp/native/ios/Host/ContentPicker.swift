// Purpose: Adapt explicit iOS content selection to the same staging path used by the share extension.
// Author: GPT-5 (Codex)
// Created: 2026-12-09

import PhotosUI
import UIKit
import UniformTypeIdentifiers

@MainActor
final class ContentPicker: NSObject, PHPickerViewControllerDelegate, UIDocumentPickerDelegate {
    private weak var host: UIViewController?
    private var continuation: CheckedContinuation<[InstantSharePayloadEnvelope], Error>?

    init(host: UIViewController) { self.host = host }

    func select(_ source: String) async throws -> [InstantSharePayloadEnvelope] {
        guard continuation == nil else { throw NativeFailure(message: "Finish choosing the current item first.") }
        if source == "clipboard" {
            let pasteboard = UIPasteboard.general
            if let image = pasteboard.image, let data = image.pngData() {
                let directory = FileManager.default.temporaryDirectory.appendingPathComponent("snapget-\(UUID().uuidString)")
                try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
                let url = directory.appendingPathComponent("clipboard.png")
                try data.write(to: url)
                return [InstantSharePayloadEnvelope(payloadType: .image, textContent: nil, fileURL: url,
                    filename: url.lastPathComponent, contentType: "image/png", fileSizeBytes: Int64(data.count))]
            }
            if let text = pasteboard.string, !text.isEmpty {
                let isLink = URL(string: text).map { ["https", "http"].contains($0.scheme?.lowercased() ?? "") } ?? false
                return [InstantSharePayloadEnvelope(payloadType: isLink ? .link : .text, textContent: text,
                    fileURL: nil, filename: nil, contentType: "text/plain", fileSizeBytes: Int64(text.utf8.count))]
            }
            throw NativeFailure(message: "No supported content on the clipboard. Copy text, a link, or an image first.")
        }
        guard ["photos", "files"].contains(source), let host, host.presentedViewController == nil else {
            throw NativeFailure(message: "Could not open the picker. Close the current dialog and try again.")
        }
        return try await withCheckedThrowingContinuation { continuation in
            self.continuation = continuation
            if source == "photos" {
                var configuration = PHPickerConfiguration()
                configuration.filter = .any(of: [.images, .videos])
                configuration.selectionLimit = 1
                configuration.preferredAssetRepresentationMode = .current
                let picker = PHPickerViewController(configuration: configuration)
                picker.delegate = self
                host.present(picker, animated: true)
            } else {
                let picker = UIDocumentPickerViewController(forOpeningContentTypes: [.data], asCopy: true)
                picker.allowsMultipleSelection = false
                picker.delegate = self
                host.present(picker, animated: true)
            }
        }
    }

    func picker(_ picker: PHPickerViewController, didFinishPicking results: [PHPickerResult]) {
        picker.dismiss(animated: true)
        guard !results.isEmpty else { complete(.success([])); return }
        let item = NSExtensionItem()
        item.attachments = results.map(\.itemProvider)
        Task {
            do {
                let content = try await InstantSharePayloadExtractor.extract(from: [item])
                complete(.success(await prepareAlbumSelection(content)))
            } catch { complete(.failure(error)) }
        }
    }

    private func prepareAlbumSelection(_ content: [InstantSharePayloadEnvelope]) async -> [InstantSharePayloadEnvelope] {
        guard content.count == 1, let video = content.first, video.payloadType == .video,
              let source = video.fileURL,
              let destination = await AlbumVideoExport.preferredMP4(for: source, contentType: video.contentType),
              let size = try? destination.resourceValues(forKeys: [.fileSizeKey]).fileSize, size > 0 else {
            return content
        }
        try? FileManager.default.removeItem(at: source)
        return [InstantSharePayloadEnvelope(payloadType: .video, textContent: nil, fileURL: destination,
            filename: destination.lastPathComponent, contentType: "video/mp4", fileSizeBytes: Int64(size))]
    }

    func documentPicker(_ controller: UIDocumentPickerViewController, didPickDocumentsAt urls: [URL]) {
        guard urls.count <= 1 else { complete(.failure(NativeFailure(message: "You can share one item at a time. Choose a single item."))); return }
        var envelopes: [InstantSharePayloadEnvelope] = []
        do {
            for url in urls {
                let scoped = url.startAccessingSecurityScopedResource()
                defer { if scoped { url.stopAccessingSecurityScopedResource() } }
                let directory = FileManager.default.temporaryDirectory.appendingPathComponent("snapget-\(UUID().uuidString)")
                try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
                let destination = directory.appendingPathComponent(url.lastPathComponent)
                do { try FileManager.default.copyItem(at: url, to: destination) }
                catch { try? FileManager.default.removeItem(at: directory); throw error }
                let type = UTType(filenameExtension: url.pathExtension)
                envelopes.append(InstantSharePayloadEnvelope(
                    payloadType: type?.conforms(to: .image) == true ? .image : .file,
                    textContent: nil, fileURL: destination, filename: destination.lastPathComponent,
                    contentType: type?.preferredMIMEType ?? "application/octet-stream",
                    fileSizeBytes: Int64(try destination.resourceValues(forKeys: [.fileSizeKey]).fileSize ?? 0)))
            }
            complete(.success(envelopes))
        } catch {
            InstantSharePayloadExtractor.removeTemporaryFiles(envelopes.compactMap(\.fileURL))
            complete(.failure(error))
        }
    }

    func documentPickerWasCancelled(_ controller: UIDocumentPickerViewController) { complete(.success([])) }

    func cancel() { complete(.failure(NativeFailure(message: "The picker closed. Try again."))) }

    private func complete(_ result: Result<[InstantSharePayloadEnvelope], Error>) {
        let continuation = continuation
        self.continuation = nil
        continuation?.resume(with: result)
    }
}
