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
        guard continuation == nil else { throw NativeFailure(message: "请先完成当前内容选择。") }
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
            throw NativeFailure(message: "剪贴板为空或内容类型不受支持，请先复制文字、链接或图片。")
        }
        guard ["photos", "files"].contains(source), let host, host.presentedViewController == nil else {
            throw NativeFailure(message: "无法打开内容选择器，请关闭当前弹窗后重试。")
        }
        return try await withCheckedThrowingContinuation { continuation in
            self.continuation = continuation
            if source == "photos" {
                var configuration = PHPickerConfiguration()
                configuration.filter = .images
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
            do { complete(.success(try await InstantSharePayloadExtractor.extract(from: [item]))) }
            catch { complete(.failure(error)) }
        }
    }

    func documentPicker(_ controller: UIDocumentPickerViewController, didPickDocumentsAt urls: [URL]) {
        guard urls.count <= 1 else { complete(.failure(NativeFailure(message: "每次只能分享一项内容，请重新选择。"))); return }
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

    func cancel() { complete(.failure(NativeFailure(message: "内容选择已结束，请重试。"))) }

    private func complete(_ result: Result<[InstantSharePayloadEnvelope], Error>) {
        let continuation = continuation
        self.continuation = nil
        continuation?.resume(with: result)
    }
}
