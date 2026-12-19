// Purpose: Verify iOS contract validation and provider-file ownership at their decision boundaries.
// Author: GPT-5 (Codex)
// Created: 2026-12-09

import XCTest
import UIKit
import UniformTypeIdentifiers
@testable import SnapGet

final class ModelAndStagingTests: XCTestCase {
    func testShareLinkRequiresHTTPSAndSeparateValidPorts() throws {
        let base = "https://dl.boldman.net/share?ips=127.0.0.1&p=8000&sp=8443&sid=session&opt=secret&did=device"
        let parsed = try Endpoint.shareLink(URL(string: base)!)
        XCTAssertEqual(parsed.httpPort, 8000)
        XCTAssertEqual(parsed.tlsPort, 8443)
        XCTAssertEqual(parsed.deviceId, "device")
        for invalid in [
            base.replacingOccurrences(of: "https:", with: "http:"),
            base.replacingOccurrences(of: "sp=8443", with: "sp=0"),
            base.replacingOccurrences(of: "opt=secret", with: "opt="),
            base.replacingOccurrences(of: "ips=127.0.0.1", with: "ips=user@host"),
        ] { XCTAssertThrowsError(try Endpoint.shareLink(URL(string: invalid)!)) }
    }

    func testBridgeEndpointSuppliesOptionalDisplayDefaults() throws {
        let endpoint = try decode(Endpoint.self, from: ["hosts": ["127.0.0.1"], "httpPort": 8000, "tlsPort": 8443])
        XCTAssertEqual(endpoint.name, "Computer")
        try endpoint.validate()
    }

    func testManifestPreservesOrderAndInlineContent() throws {
        let items = try ReceivedItem.manifest(JSONSerialization.data(withJSONObject: [
            "file_count": 2, "files": [
                ["index": 7, "type": "text", "content": "中文"],
                ["index": 2, "type": "file", "filename": "test.bin", "size_bytes": 42],
            ],
        ]))
        XCTAssertEqual(items.map(\.index), [7, 2])
        XCTAssertEqual(items[0].content, "中文")
        XCTAssertEqual(items[0].status, "pending")
        XCTAssertEqual(items[1].total, 42)
    }

    func testManifestRejectsDuplicateIndicesAndMissingInlineBody() throws {
        for files: [[String: Any]] in [
            [["index": 0, "type": "text"]],
            [["index": 0, "type": "text", "content": "a"], ["index": 0, "type": "file"]],
            [["index": 0, "type": "file", "content": "inline"]],
            [["index": -1, "type": "file"]],
            [["index": 0, "type": "unknown"]],
            [["index": 0, "type": "file", "size_bytes": -1]],
            [["index": true, "type": "file"]],
            [["index": 0, "type": "file", "size_bytes": "42"]],
            [["index": 0, "type": "file", "filename": 42]],
        ] {
            XCTAssertThrowsError(try ReceivedItem.manifest(JSONSerialization.data(withJSONObject: [
                "file_count": files.count, "files": files,
            ])))
        }
    }

    @MainActor
    func testAttachmentsTakePriorityAndDismissRemovesOwnedFiles() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let store = try ShareStore(root: root)
        let source = root.appendingPathComponent("original.txt")
        try Data("文件内容".utf8).write(to: source)
        try store.accept([
            InstantSharePayloadEnvelope(payloadType: .file, textContent: nil, fileURL: source,
                filename: "中文.txt", contentType: "text/plain", fileSizeBytes: nil),
            InstantSharePayloadEnvelope(payloadType: .text, textContent: "caption", fileURL: nil,
                filename: nil, contentType: nil, fileSizeBytes: nil),
        ])
        let payload = try XCTUnwrap(store.inbox.first)
        XCTAssertEqual(payload.type, "file")
        XCTAssertEqual(payload.ignored, 1)
        let file = try XCTUnwrap(payload.files?.first)
        let staged = try store.file(file.handle)
        XCTAssertEqual(try Data(contentsOf: staged), Data("文件内容".utf8))
        XCTAssertEqual(file.previewText, "文件内容")
        XCTAssertNotEqual(staged, source)
        store.dismiss(payload.id)
        XCTAssertTrue(store.inbox.isEmpty)
        XCTAssertThrowsError(try store.file(file.handle))
        XCTAssertTrue(FileManager.default.fileExists(atPath: source.path))
    }

    @MainActor
    func testStagedFilenameDoesNotStartWithDot() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let store = try ShareStore(root: root)
        let source = root.appendingPathComponent(".hidden.txt")
        try Data("hidden".utf8).write(to: source)

        try store.accept([InstantSharePayloadEnvelope(payloadType: .file, textContent: nil,
            fileURL: source, filename: ".hidden.txt", contentType: "text/plain", fileSizeBytes: nil)])

        let file = try XCTUnwrap(store.inbox.first?.files?.first)
        XCTAssertEqual(file.filename, "hidden.txt")
        XCTAssertFalse(try store.file(file.handle).lastPathComponent.hasPrefix("."))
    }

    @MainActor
    func testSecondItemIsRejectedUntilPendingContentIsDismissed() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let store = try ShareStore(root: root)
        let first = InstantSharePayloadEnvelope(payloadType: .text, textContent: "keep",
            fileURL: nil, filename: nil, contentType: nil, fileSizeBytes: nil)
        let second = InstantSharePayloadEnvelope(payloadType: .text, textContent: "next",
            fileURL: nil, filename: nil, contentType: nil, fileSizeBytes: nil)
        try store.accept([first])
        XCTAssertThrowsError(try store.accept([second]))
        XCTAssertEqual(store.inbox.map(\.text), ["keep"])
        XCTAssertFalse(try store.accept([]))
        store.dismiss(try XCTUnwrap(store.inbox.first?.id))
        try store.accept([second])
        XCTAssertEqual(store.inbox.map(\.text), ["next"])
    }

    @MainActor
    func testMultipleFilesOrTextsAreRejectedWithoutStaging() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let store = try ShareStore(root: root)
        let files = (0..<2).map {
            InstantSharePayloadEnvelope(payloadType: .file, textContent: nil,
                fileURL: root.appendingPathComponent("\($0).bin"), filename: nil, contentType: nil, fileSizeBytes: nil)
        }
        XCTAssertThrowsError(try store.accept(files)) { error in
            XCTAssertTrue(error.localizedDescription.contains("You can share one item at a time"))
        }
        let text = InstantSharePayloadEnvelope(payloadType: .text, textContent: "text",
            fileURL: nil, filename: nil, contentType: nil, fileSizeBytes: nil)
        XCTAssertThrowsError(try store.accept([text, text]))
        XCTAssertTrue(store.inbox.isEmpty)
        XCTAssertTrue(try FileManager.default.contentsOfDirectory(atPath: root.path).isEmpty)
    }

    @MainActor
    func testRejectedSecondFileReleasesExtractedTemporaryBytes() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let extracted = FileManager.default.temporaryDirectory.appendingPathComponent("snapget-\(UUID().uuidString)")
        defer {
            try? FileManager.default.removeItem(at: root)
            try? FileManager.default.removeItem(at: extracted)
        }
        let store = try ShareStore(root: root)
        try store.accept([InstantSharePayloadEnvelope(payloadType: .text, textContent: "keep",
            fileURL: nil, filename: nil, contentType: nil, fileSizeBytes: nil)])
        try FileManager.default.createDirectory(at: extracted, withIntermediateDirectories: true)
        let source = extracted.appendingPathComponent("rejected.bin")
        try Data([1, 2, 3]).write(to: source)
        XCTAssertThrowsError(try store.accept([InstantSharePayloadEnvelope(payloadType: .file, textContent: nil,
            fileURL: source, filename: nil, contentType: nil, fileSizeBytes: nil)]))
        XCTAssertFalse(FileManager.default.fileExists(atPath: extracted.path))
        XCTAssertEqual(store.inbox.map(\.text), ["keep"])
    }

    @MainActor
    func testVideoProviderWinsOverPreviewImageAndText() async throws {
        let provider = NSItemProvider()
        provider.registerDataRepresentation(forTypeIdentifier: UTType.mpeg4Movie.identifier, visibility: .all) { completion in
            completion(Data("original-video".utf8), nil)
            return nil
        }
        provider.registerDataRepresentation(forTypeIdentifier: UTType.png.identifier, visibility: .all) { completion in
            completion(Data("preview".utf8), nil)
            return nil
        }
        provider.registerObject("caption" as NSString, visibility: .all)
        let item = NSExtensionItem()
        item.attachments = [provider]
        let payloads = try await InstantSharePayloadExtractor.extract(from: [item])
        defer { InstantSharePayloadExtractor.removeTemporaryFiles(payloads.compactMap(\.fileURL)) }
        XCTAssertEqual(payloads.count, 1)
        XCTAssertEqual(payloads[0].payloadType, .video)
        XCTAssertEqual(try Data(contentsOf: XCTUnwrap(payloads[0].fileURL)), Data("original-video".utf8))
    }

    @MainActor
    func testTenAttachmentsAndCaptionRemainAValidBatch() async throws {
        let image = UIImage(systemName: "star")!.pngData()!
        let item = NSExtensionItem()
        item.attachments = (0..<10).map { _ in
            let provider = NSItemProvider()
            provider.registerDataRepresentation(forTypeIdentifier: UTType.png.identifier, visibility: .all) { completion in
                completion(image, nil)
                return nil
            }
            return provider
        } + [NSItemProvider(object: "caption" as NSString)]
        let envelopes = try await InstantSharePayloadExtractor.extract(from: [item])
        defer { InstantSharePayloadExtractor.removeTemporaryFiles(envelopes.compactMap(\.fileURL)) }
        XCTAssertEqual(envelopes.filter { $0.fileURL != nil }.count, 10)
        XCTAssertEqual(envelopes.count, 11)
    }
}
