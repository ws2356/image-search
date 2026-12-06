//
// Purpose: Prevent video attachments from becoming empty text or skipped uploads.
// Author: GPT-5 (Codex)
// Created: 2026-12-07
//
import ComposableArchitecture
import Common
import Security
import UIKit
import UniformTypeIdentifiers
import XCTest
@testable import ISFromMobile

@MainActor
final class InstantShareVideoSharingTests: XCTestCase {
    private func videoEnvelope() -> InstantSharePayloadEnvelope {
        InstantSharePayloadEnvelope(
            payloadType: .video, textContent: nil,
            fileURL: URL(fileURLWithPath: "/tmp/clip.mov"),
            filename: "clip.mov", contentType: "video/quicktime", fileSizeBytes: 4096
        )
    }

    func testVideoSurvivesEnvelopeMappingWithFileProtocolMetadata() throws {
        let items = try SharedItems(envelopes: [videoEnvelope()])
        guard case .files(let files) = items else {
            return XCTFail("Video must be represented as a file attachment")
        }
        XCTAssertEqual(files.count, 1)
        XCTAssertEqual(files[0].filename, "clip.mov")
        XCTAssertEqual(files[0].contentType, "video/quicktime")
        XCTAssertEqual(files[0].fileSizeBytes, 4096)
        XCTAssertEqual(items.payloadClass, "file")
        XCTAssertEqual(items.targetIntent, "clipboard_or_file")
        XCTAssertEqual(videoEnvelope().targetIntent, "clipboard_or_file")
    }

    func testVideoAndImageTakePrecedenceOverAuxiliaryText() throws {
        let image = InstantSharePayloadEnvelope(
            payloadType: .image, textContent: nil,
            fileURL: URL(fileURLWithPath: "/tmp/photo.jpg"),
            filename: "photo.jpg", contentType: "image/jpeg", fileSizeBytes: 1024
        )
        let caption = InstantSharePayloadEnvelope(
            payloadType: .text, textContent: "A caption", fileURL: nil,
            filename: nil, contentType: "text/plain", fileSizeBytes: 9
        )
        let items = try SharedItems(envelopes: [caption, image, videoEnvelope()])
        guard case .files(let files) = items else {
            return XCTFail("Mixed attachments must use a file batch")
        }
        XCTAssertEqual(files.map(\.filename), ["photo.jpg", "clip.mov"])
    }

    func testImageOnlyShareKeepsImageProtocol() throws {
        let image = InstantSharePayloadEnvelope(
            payloadType: .image, textContent: nil,
            fileURL: URL(fileURLWithPath: "/tmp/photo.jpg"),
            filename: "photo.jpg", contentType: "image/jpeg", fileSizeBytes: 1024
        )
        let items = try SharedItems(envelopes: [image])
        XCTAssertEqual(items.payloadClass, "image")
        guard case .images(let images) = items else { return XCTFail("Expected images") }
        XCTAssertEqual(images.map(\.filename), ["photo.jpg"])
    }

    func testOrdinaryFileUsesFileProtocol() throws {
        let envelope = InstantSharePayloadEnvelope(
            payloadType: .file, textContent: nil,
            fileURL: URL(fileURLWithPath: "/tmp/archive.zip"),
            filename: "archive.zip", contentType: "application/zip", fileSizeBytes: 512
        )
        let items = try SharedItems(envelopes: [envelope])
        XCTAssertEqual(items.payloadClass, "file")
        XCTAssertEqual(items.targetIntent, "clipboard_or_file")
    }

    func testEmptyAndMissingAttachmentsAreRejected() {
        XCTAssertThrowsError(try SharedItems(envelopes: []))
        XCTAssertThrowsError(try SharedItems(envelopes: [
            InstantSharePayloadEnvelope(
                payloadType: .video, textContent: nil, fileURL: nil,
                filename: "missing.mov", contentType: "video/quicktime", fileSizeBytes: nil
            ),
        ]))
    }

    func testVideoProviderWinsOverTextAndRetainsOriginalBytes() async throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        let source = directory.appendingPathComponent("original.mp4")
        let bytes = Data((0..<4096).map { UInt8($0 % 256) })
        try bytes.write(to: source)

        let provider = NSItemProvider()
        provider.registerDataRepresentation(forTypeIdentifier: UTType.plainText.identifier, visibility: .all) {
            completion in
            completion(Data("Video caption".utf8), nil)
            return nil
        }
        provider.registerFileRepresentation(
            forTypeIdentifier: UTType.mpeg4Movie.identifier, fileOptions: [], visibility: .all
        ) { completion in
            completion(source, false, nil)
            return nil
        }
        let item = NSExtensionItem()
        item.attachments = [provider]

        let envelopes = try await InstantSharePayloadExtractor.extract(from: [item])
        XCTAssertEqual(envelopes.count, 1)
        let envelope = try XCTUnwrap(envelopes.first)
        let staged = try XCTUnwrap(envelope.fileURL)
        defer { try? FileManager.default.removeItem(at: staged.deletingLastPathComponent()) }
        XCTAssertEqual(envelope.payloadType, .video)
        XCTAssertEqual(envelope.filename, "original.mp4")
        XCTAssertEqual(envelope.contentType, "video/mp4")
        XCTAssertEqual(envelope.fileSizeBytes, Int64(bytes.count))
        XCTAssertNotEqual(staged, source)
        InstantSharePayloadExtractor.removeTemporaryFiles([source])
        XCTAssertTrue(FileManager.default.fileExists(atPath: source.path))
        try FileManager.default.removeItem(at: source)
        XCTAssertEqual(try Data(contentsOf: staged), bytes)
        InstantSharePayloadExtractor.removeTemporaryFiles([staged])
        XCTAssertFalse(FileManager.default.fileExists(atPath: staged.path))
    }

    func testArchiveProviderRetainsBinaryBytes() async throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        let source = directory.appendingPathComponent("archive.zip")
        let bytes = Data([0x50, 0x4b, 0x03, 0x04, 0x00, 0xff, 0x80])
        try bytes.write(to: source)
        let provider = NSItemProvider()
        provider.registerFileRepresentation(
            forTypeIdentifier: UTType.zip.identifier, fileOptions: [], visibility: .all
        ) { completion in
            completion(source, false, nil)
            return nil
        }
        let item = NSExtensionItem()
        item.attachments = [provider]

        let envelopes = try await InstantSharePayloadExtractor.extract(from: [item])
        defer { InstantSharePayloadExtractor.removeTemporaryFiles(envelopes.compactMap(\.fileURL)) }
        let envelope = try XCTUnwrap(envelopes.first)
        XCTAssertEqual(envelope.payloadType, .file)
        XCTAssertEqual(envelope.filename, "archive.zip")
        XCTAssertEqual(envelope.contentType, "application/zip")
        XCTAssertEqual(try Data(contentsOf: XCTUnwrap(envelope.fileURL)), bytes)
    }

    func testFlowLoadsVideoInsteadOfLeavingDefaultEmptyText() async throws {
        @Shared(.instantShareContext) var context
        $context.withLock { $0 = InstantShareContext() }
        let envelopes = [videoEnvelope()]
        let store = TestStore(initialState: FlowFeature.State()) {
            FlowFeature()
        } withDependencies: {
            $0.instantShareExtensionContext = InstantShareExtensionContextClient(nil)
            $0.identityClient = Self.identity
            $0.payloadExtractor.extract = { _ in envelopes }
        }
        await store.send(.onAppear) {
            $0.destination = .discover(DiscoverFeature.State())
        }
        XCTAssertTrue(context.isLoadingSharedItems)
        await store.receive(\.sharedItemsLoaded)
        XCTAssertFalse(context.isLoadingSharedItems)
        XCTAssertEqual(context.sharedItems, try SharedItems(envelopes: envelopes))
        await store.finish()
    }

    func testExtractionFailureShowsAnError() async {
        @Shared(.instantShareContext) var context
        $context.withLock { $0 = InstantShareContext() }
        let error = InstantSharePayloadExtractorError.noSupportedItems
        let store = TestStore(initialState: FlowFeature.State()) {
            FlowFeature()
        } withDependencies: {
            $0.instantShareExtensionContext = InstantShareExtensionContextClient(nil)
            $0.identityClient = Self.identity
            $0.payloadExtractor.extract = { _ in throw error }
        }
        await store.send(.onAppear) {
            $0.destination = .discover(DiscoverFeature.State())
        }
        await store.receive(\.sharedItemsFailed) {
            $0.destination = .error(ErrorFeature.State(message: error.localizedDescription))
        }
        XCTAssertFalse(context.isLoadingSharedItems)
        await store.finish()
    }

    func testEmptyShareCannotStartSending() async {
        @Shared(.instantShareContext) var context
        $context.withLock { $0 = InstantShareContext(targetDevice: Self.pc) }
        let store = TestStore(initialState: DiscoverFeature.State(selectedDevice: Self.pc)) {
            DiscoverFeature()
        }
        await store.send(.send)
        await store.finish()
    }

    func testLoadingShareCannotStartSending() async throws {
        @Shared(.instantShareContext) var context
        let items = try SharedItems(envelopes: [videoEnvelope()])
        $context.withLock {
            $0 = InstantShareContext(targetDevice: Self.pc, sharedItems: items, isLoadingSharedItems: true)
        }
        let store = TestStore(initialState: DiscoverFeature.State(selectedDevice: Self.pc)) {
            DiscoverFeature()
        }
        await store.send(.send)
        await store.finish()
    }

    func testAuthenticatedTransferActuallyUploadsFiles() async throws {
        @Shared(.instantShareContext) var context
        let items = try SharedItems(envelopes: [videoEnvelope()])
        $context.withLock {
            $0 = InstantShareContext(targetDevice: Self.pc, sharedItems: items)
        }
        let uploaded = expectation(description: "File upload completed")
        let store = TestStore(initialState: TransferFeature.State()) {
            TransferFeature()
        } withDependencies: {
            $0.identityClient = Self.identity
            $0.uploadClient.uploadFiles = { hosts, port, _, _, files, _ in
                XCTAssertEqual(hosts, ["127.0.0.1"])
                XCTAssertEqual(port, 8443)
                XCTAssertEqual(files.map(\.filename), ["clip.mov"])
                uploaded.fulfill()
            }
        }
        await store.send(.startTransfer)
        await store.receive(\.transferCompleted)
        await store.receive(\.delegate.transferSucceeded)
        await fulfillment(of: [uploaded], timeout: 1)
        await store.finish()
    }

    func testTrustedRevisitUploadsVideoWithoutPairingAgain() async throws {
        @Shared(.instantShareContext) var context
        let items = try SharedItems(envelopes: [videoEnvelope()])
        $context.withLock { $0 = InstantShareContext(targetDevice: Self.pc, sharedItems: items) }
        let uploaded = expectation(description: "Revisit file upload completed")
        let store = TestStore(initialState: PendingRevisitFeature.State()) {
            PendingRevisitFeature()
        } withDependencies: {
            $0.identityClient = Self.identity
            $0.uploadClient.uploadFiles = { _, _, _, _, files, _ in
                XCTAssertEqual(files.map(\.filename), ["clip.mov"])
                uploaded.fulfill()
            }
        }
        await store.send(.attemptRevisit)
        await store.receive(\.delegate.revisitSucceeded)
        await fulfillment(of: [uploaded], timeout: 1)
        await store.finish()
    }

    func testFailedFileUploadCannotReportSuccess() async throws {
        @Shared(.instantShareContext) var context
        let items = try SharedItems(envelopes: [videoEnvelope()])
        $context.withLock { $0 = InstantShareContext(targetDevice: Self.pc, sharedItems: items) }
        let error = InstantShareUploadClientError.uploadFailed("Connection interrupted")
        let store = TestStore(initialState: TransferFeature.State()) {
            TransferFeature()
        } withDependencies: {
            $0.identityClient = Self.identity
            $0.uploadClient.uploadFiles = { _, _, _, _, _, _ in throw error }
        }
        await store.send(.startTransfer)
        await store.receive(\.transferFailed)
        await store.receive(\.delegate.transferFailed)
        await store.finish()
    }

    func testFileUploadUsesSignedFileEndpointAndEncodedFilename() async throws {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [VideoUploadURLProtocol.self]
        let session = URLSession(configuration: configuration)
        defer { session.invalidateAndCancel() }
        let client = InstantShareUploadClient(urlSession: session, appIdentityProvider: VideoUploadIdentity())
        let file = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try Data((0..<4096).map { UInt8($0 % 256) }).write(to: file)
        defer { try? FileManager.default.removeItem(at: file) }
        await VideoUploadURLProtocol.recorder.reset()
        let filename = "\u{89C6}\u{9891} + clip.mov"

        try await client.uploadFiles(
            hosts: ["127.0.0.1"], port: 8443, sessionID: "session", correlationID: "correlation",
            urls: [(file, filename, "video/quicktime"), (file, "archive.zip", "application/zip")]
        )

        let requests = await VideoUploadURLProtocol.recorder.requests
        XCTAssertEqual(requests.count, 2)
        let request = try XCTUnwrap(requests.first)
        XCTAssertEqual(request.url?.path, "/api/instant-share/v1/transfer/file")
        XCTAssertEqual(request.httpMethod, "POST")
        XCTAssertEqual(request.value(forHTTPHeaderField: "Content-Type"), "video/quicktime")
        XCTAssertEqual(request.value(forHTTPHeaderField: "X-File-Count"), "2")
        XCTAssertNil(request.value(forHTTPHeaderField: "X-Image-Count"))
        XCTAssertEqual(request.value(forHTTPHeaderField: "X-Session-Id"), "session")
        XCTAssertEqual(request.value(forHTTPHeaderField: "X-Correlation-Id"), "correlation")
        XCTAssertEqual(request.value(forHTTPHeaderField: "X-Session-Signature"), "signed-session")
        XCTAssertEqual(request.value(forHTTPHeaderField: "X-Peer-Device-Id"), "test-phone")
        let encoded = try XCTUnwrap(request.value(forHTTPHeaderField: "X-Instant-Share-Filename-Encoded"))
        XCTAssertEqual(encoded.removingPercentEncoding, filename)
        XCTAssertTrue(encoded.contains("%2B"))
        XCTAssertEqual(requests.last?.value(forHTTPHeaderField: "X-File-Count"), "2")
        XCTAssertEqual(requests.last?.value(forHTTPHeaderField: "Content-Type"), "application/zip")
    }

    private static let pc = InstantShareDiscoveredPC(
        id: "pc", name: "Test PC", hosts: ["127.0.0.1"], port: 8080, tlsPort: 8443
    )
    private static let identity = IdentityClient(
        selfCertificatePEM: { "" }, importPeerCertificate: { _ in },
        initialize: {}, currentDeviceName: { "Test iPhone" }, deviceUUID: { "test-phone" }
    )
}

private actor VideoUploadRequestRecorder {
    var requests: [URLRequest] = []
    func append(_ request: URLRequest) { requests.append(request) }
    func reset() { requests = [] }
}

private final class VideoUploadURLProtocol: URLProtocol, @unchecked Sendable {
    static let recorder = VideoUploadRequestRecorder()

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func startLoading() {
        Task {
            await Self.recorder.append(request)
            let response = HTTPURLResponse(url: request.url!, statusCode: 200, httpVersion: nil, headerFields: nil)!
            client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
            client?.urlProtocol(self, didLoad: Data("{\"accepted\":true}".utf8))
            client?.urlProtocolDidFinishLoading(self)
        }
    }
    override func stopLoading() {}
}

private struct VideoUploadIdentity: AppIdentityProviding {
    func initialize() async throws {}
    func selfCertificate() async throws -> SecCertificate { throw URLError(.unsupportedURL) }
    func selfIdentity() async throws -> SecIdentity { throw URLError(.unsupportedURL) }
    func signSessionID(_ sessionID: String) async throws -> (signature: String, algorithm: String) {
        ("signed-\(sessionID)", "ecdsa-sha256")
    }
    func deviceUUID() async throws -> String { "test-phone" }
    func importPeerCertificate(_ cert: SecCertificate) async throws {}
    func importPeerCertificate(pem: String) async throws {}
    func peerCertificate(forPubkeyHash hash: Data) async throws -> SecCertificate? { nil }
    func peerCertificate(for cert: SecCertificate) async throws -> SecCertificate? { nil }
    func deletePeerCertificate(forPubkeyHash hash: Data) async throws {}
    func loadAllPeerCertificates() async throws -> [SecCertificate] { [] }
}
