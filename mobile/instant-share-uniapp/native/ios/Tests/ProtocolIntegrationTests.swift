// Purpose: Exercise real iOS sessions against the repository's actual desktop HTTP and TLS services.
// Author: GPT-5 (Codex)
// Created: 2026-12-09

import Common
import CryptoKit
import UIKit
import WebKit
import XCTest
@testable import SnapGet

@MainActor
final class ProtocolIntegrationTests: XCTestCase {
    private var controlURL: String {
        get throws {
            guard let url = Bundle(for: Self.self).object(forInfoDictionaryKey: "SnapGetPCControlURL") as? String,
                  url.hasPrefix("http://127.0.0.1:") else {
                throw XCTSkip("Run pnpm test:ios to start the isolated real-PC fixture.")
            }
            return url
        }
    }

    private func control(_ path: String = "/") async throws -> [String: Any] {
        let (data, response) = try await URLSession.shared.data(from: URL(string: try controlURL + path)!)
        XCTAssertEqual((response as? HTTPURLResponse)?.statusCode, 200)
        return try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
    }

    private func makeController(_ supplied: SessionController? = nil) async throws -> (SessionController, Endpoint) {
        _ = try await control("/features/supported")
        let state = try await control()
        let endpoint = Endpoint(id: "ios-fixture-\(state["httpPort"]!)",
            deviceId: try XCTUnwrap(state["deviceId"] as? String), name: "PC transfer fixture",
            hosts: ["127.0.0.1"], httpPort: try XCTUnwrap(state["httpPort"] as? Int),
            tlsPort: try XCTUnwrap(state["tlsPort"] as? Int))
        let trusts = supplied?.trusts ?? TrustRepository()
        try await trusts.initialize()
        if trusts.peers.contains(where: { $0.deviceId == endpoint.deviceId }) { try await trusts.forget(endpoint.deviceId) }
        let controller = try supplied ?? SessionController(shares: ShareStore(), trusts: trusts)
        try await controller.initialize()
        return (controller, endpoint)
    }

    private func wait(_ controller: SessionController, phases: [String], timeout: TimeInterval = 20,
                      replacing previousID: String? = nil) async throws {
        let deadline = Date().addingTimeInterval(timeout)
        while Date() < deadline {
            if let flow = controller.flow, flow.id != previousID {
                if phases.contains(flow.phase) { return }
                if flow.phase == "failed" { throw NativeFailure(message: "Unexpected failure: \(flow.message)") }
            }
            try await Task.sleep(nanoseconds: 50_000_000)
        }
        throw NativeFailure(message: "Timed out waiting for \(phases): \(controller.flow?.phase ?? "nil") \(controller.flow?.message ?? "")")
    }

    private func text(_ value: String) -> InstantSharePayloadEnvelope {
        InstantSharePayloadEnvelope(payloadType: .text, textContent: value, fileURL: nil,
            filename: nil, contentType: nil, fileSizeBytes: nil)
    }

    private func send(_ controller: SessionController, endpoint: Endpoint) async throws {
        let payload = try XCTUnwrap(controller.shares.inbox.last)
        _ = try await controller.handle("send", params: ["payloadId": payload.id, "device": endpoint.jsonObject()])
    }

    private func pair(_ controller: SessionController) async throws {
        try await wait(controller, phases: ["pin"])
        let state = try await control()
        _ = try await controller.handle("confirmPin", params: [
            "flowId": try XCTUnwrap(controller.flow?.id), "pin": try XCTUnwrap(state["pin"] as? String),
        ])
        try await wait(controller, phases: ["completed"])
    }

    private func finish(_ controller: SessionController) async throws {
        _ = try await controller.handle("finish", params: ["flowId": try XCTUnwrap(controller.flow?.id)])
    }

    func testFirstPINWrongPINRetryAndTrustedTextUpload() async throws {
        let (controller, endpoint) = try await makeController()
        try controller.accept([text("iOS first 中文")])
        try await send(controller, endpoint: endpoint)
        try await wait(controller, phases: ["pin"])
        let pinState = try await control()
        let pin = try XCTUnwrap(pinState["pin"] as? String)
        _ = try await controller.handle("confirmPin", params: [
            "flowId": try XCTUnwrap(controller.flow?.id), "pin": pin == "0000" ? "9999" : "0000",
        ])
        let deadline = Date().addingTimeInterval(5)
        while controller.flow?.message.isEmpty == true && Date() < deadline { try await Task.sleep(nanoseconds: 50_000_000) }
        XCTAssertEqual(controller.flow?.phase, "pin", controller.flow?.message ?? "")
        XCTAssertFalse(controller.flow?.message.isEmpty ?? true)
        try await pair(controller)
        XCTAssertTrue(controller.trusts.peers.contains(where: { $0.deviceId == endpoint.deviceId }))
        try await finish(controller)
        let before = try await control()["handshakes"] as? Int
        try controller.accept([text("iOS trusted 中文")])
        try await send(controller, endpoint: endpoint)
        try await wait(controller, phases: ["completed"])
        let state = try await control()
        XCTAssertEqual(state["handshakes"] as? Int, before)
        XCTAssertEqual(Array((state["clipboardTexts"] as? [String] ?? []).suffix(2)), ["iOS first 中文", "iOS trusted 中文"])
        try await finish(controller)
    }

    func testFileFeatureErrorsStopBeforePairingAndPreservePayload() async throws {
        let (controller, endpoint) = try await makeController()
        let source = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString + ".bin")
        defer { try? FileManager.default.removeItem(at: source) }
        try Data([0, 1, 2]).write(to: source)
        try controller.accept([InstantSharePayloadEnvelope(payloadType: .file, textContent: nil, fileURL: source,
            filename: "test.bin", contentType: "application/octet-stream", fileSizeBytes: 3)])
        let payloadID = try XCTUnwrap(controller.shares.inbox.last?.id)
        for (mode, error) in [
            ("old", "PC_FEATURE_UNSUPPORTED"), ("old405", "PC_FEATURE_UNSUPPORTED"),
            ("unsupported", "PC_FEATURE_UNSUPPORTED"), ("invalid", "PC_FEATURE_QUERY_FAILED"),
            ("error", "PC_FEATURE_QUERY_FAILED"),
        ] {
            let before = try await control("/features/" + mode)
            try await send(controller, endpoint: endpoint)
            try await wait(controller, phases: ["failed"])
            XCTAssertEqual(controller.flow?.errorCode, error)
            let after = try await control()
            XCTAssertEqual(after["handshakes"] as? Int, before["handshakes"] as? Int)
            XCTAssertEqual(after["uploadRequests"] as? Int, before["uploadRequests"] as? Int)
            try await finish(controller)
            XCTAssertEqual(controller.shares.inbox.last?.id, payloadID)
        }
    }

    func testImageAndVideoSendIndividuallyPreservesOriginalBytes() async throws {
        let (controller, endpoint) = try await makeController()
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        let image = directory.appendingPathComponent("原图.png")
        let video = directory.appendingPathComponent("原视频.mp4")
        let imageData = Data([137, 80, 78, 71, 0, 255])
        let videoData = Data((0..<1024).map { UInt8($0 % 256) })
        try imageData.write(to: image)
        try videoData.write(to: video)
        let envelopes = [
            InstantSharePayloadEnvelope(payloadType: .image, textContent: nil, fileURL: image,
                filename: image.lastPathComponent, contentType: "image/png", fileSizeBytes: Int64(imageData.count)),
            InstantSharePayloadEnvelope(payloadType: .video, textContent: nil, fileURL: video,
                filename: video.lastPathComponent, contentType: "video/mp4", fileSizeBytes: Int64(videoData.count)),
        ]
        for (index, envelope) in envelopes.enumerated() {
            try controller.accept([envelope])
            try await send(controller, endpoint: endpoint)
            if index == 0 { try await pair(controller) }
            else { try await wait(controller, phases: ["completed"]) }
            XCTAssertEqual(controller.flow?.sentItems, 1)
            try await finish(controller)
        }
        let hashes = try await control()["uploadsSha256"] as? [String: String]
        XCTAssertEqual(hashes?[image.lastPathComponent], SHA256.hash(data: imageData).map { String(format: "%02x", $0) }.joined())
        XCTAssertEqual(hashes?[video.lastPathComponent], SHA256.hash(data: videoData).map { String(format: "%02x", $0) }.joined())
    }

    func testPageSendButtonUploadsImagesVideosAndFilesThroughNativeBridge() async throws {
        let host = ShareWebViewController()
        host.loadViewIfNeeded()
        defer { host.controller?.suspendDiscovery() }
        let (controller, endpoint) = try await makeController(XCTUnwrap(host.controller))
        let web = try XCTUnwrap(host.view.subviews.compactMap { $0 as? WKWebView }.first)
        let deadline = Date().addingTimeInterval(20)
        while Date() < deadline {
            let text = (try? await web.evaluateJavaScript("document.body.innerText")) as? String ?? ""
            if text.contains("Send to Computer"), !text.contains("Connect to App") { break }
            try await Task.sleep(nanoseconds: 100_000_000)
        }
        _ = try await controller.handle("stopDiscovery", params: [:])
        let hasLANBadge = try await web.evaluateJavaScript("!!document.querySelector('.brand .van-tag')") as? Bool ?? true
        XCTAssertFalse(hasLANBadge)
        try controller.accept([text("删除后重新选择")])
        let rendered = Date().addingTimeInterval(5)
        while Date() < rendered {
            if try await web.evaluateJavaScript("!!document.querySelector('.remove-content')") as? Bool == true { break }
            try await Task.sleep(nanoseconds: 50_000_000)
        }
        let selectionDisabled = try await web.evaluateJavaScript("""
            Array.from(document.querySelectorAll('button'))
                .some(button => button.textContent.includes('Choose Content') && button.disabled)
            """) as? Bool ?? false
        XCTAssertTrue(selectionDisabled)
        _ = try await web.evaluateJavaScript("document.querySelector('button[aria-label=\"Remove Pending Item\"]').click();")
        let deleted = Date().addingTimeInterval(5)
        while Date() < deleted {
            if controller.shares.inbox.isEmpty,
               try await web.evaluateJavaScript("""
                   Array.from(document.querySelectorAll('button'))
                       .some(button => button.textContent.includes('Choose Content') && !button.disabled)
                   """) as? Bool == true { break }
            try await Task.sleep(nanoseconds: 50_000_000)
        }
        XCTAssertTrue(controller.shares.inbox.isEmpty, "The card's close button must dismiss native content")
        let canSelect = try await web.evaluateJavaScript("""
            Array.from(document.querySelectorAll('button'))
                .some(button => button.textContent.includes('Choose Content') && !button.disabled)
            """) as? Bool ?? false
        XCTAssertTrue(canSelect, "Deleting content must re-enable selection")
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        let image = try XCTUnwrap(UIImage(systemName: "star")?.pngData())
        let cases: [(String, InstantSharePayloadType, String, Data)] = [
            ("桥接原图.png", .image, "image/png", image),
            ("桥接原视频.mp4", .video, "video/mp4", Data(repeating: 0x7B, count: 21 * 1024 * 1024)),
            ("桥接文件.bin", .file, "application/octet-stream", Data([0, 255, 1, 2])),
        ]
        for (name, type, mime, bytes) in cases {
            let source = directory.appendingPathComponent(name)
            try bytes.write(to: source)
            try controller.accept([InstantSharePayloadEnvelope(payloadType: type, textContent: nil,
                fileURL: source, filename: name, contentType: mime, fileSizeBytes: Int64(bytes.count))])
            var snapshot = try XCTUnwrap(controller.snapshot().jsonObject() as? [String: Any])
            snapshot["devices"] = [try endpoint.jsonObject()]
            let json = String(decoding: try JSONSerialization.data(withJSONObject: snapshot), as: UTF8.self)
            _ = try await web.evaluateJavaScript("window.SnapGetEvent(\(json));")
            // Click the actual Vue controls so the request contains the page's reactive device.
            _ = try await web.evaluateJavaScript("document.querySelector('input[name=\"device\"]').click();")
            let ready = Date().addingTimeInterval(5)
            var enabled = false
            while Date() < ready {
                enabled = try await web.evaluateJavaScript("""
                    Array.from(document.querySelectorAll('button'))
                        .some(button => button.textContent.includes('Send to Selected Computer') && !button.disabled)
                    """) as? Bool ?? false
                if enabled { break }
                try await Task.sleep(nanoseconds: 50_000_000)
            }
            XCTAssertTrue(enabled, "Send button must become enabled for \(name)")
            _ = try await web.evaluateJavaScript("""
                Array.from(document.querySelectorAll('button'))
                    .find(button => button.textContent.includes('Send to Selected Computer')).click();
                """)
            let started = Date().addingTimeInterval(5)
            while controller.flow == nil && Date() < started {
                try await Task.sleep(nanoseconds: 50_000_000)
            }
            let page = try await web.evaluateJavaScript("document.body.innerText") as? String ?? ""
            guard controller.flow != nil else {
                XCTFail("Page could not start sending \(name): \(page)")
                return
            }
            if type == .image { try await pair(controller) }
            else { try await wait(controller, phases: ["completed"]) }
            let state = try await control()
            let hashes = state["uploadsSha256"] as? [String: String]
            XCTAssertEqual(hashes?[name], SHA256.hash(data: bytes).map { String(format: "%02x", $0) }.joined())
            try await finish(controller)
        }
    }

    private func refreshedShareURL(_ kind: String) async throws -> URL {
        let state = try await control("/refresh/" + kind)
        let links = try XCTUnwrap(state["links"] as? [String: [String: String]])
        let link = try XCTUnwrap(links[kind])
        var url = URLComponents()
        url.scheme = "https"
        url.host = "dl.boldman.net"
        url.path = "/share"
        url.queryItems = [
            URLQueryItem(name: "ips", value: "127.0.0.1"),
            URLQueryItem(name: "p", value: String(try XCTUnwrap(state["httpPort"] as? Int))),
            URLQueryItem(name: "sp", value: String(try XCTUnwrap(state["tlsPort"] as? Int))),
            URLQueryItem(name: "sid", value: try XCTUnwrap(link["sessionId"])),
            URLQueryItem(name: "opt", value: try XCTUnwrap(link["optCode"])),
            URLQueryItem(name: "did", value: try XCTUnwrap(state["deviceId"] as? String)),
        ]
        return try XCTUnwrap(url.url)
    }

    func testShareLinksReceiveAutomaticallyOnColdLaunchAndFromAnExistingResult() async throws {
        let host = ShareWebViewController()
        host.acceptLink(try await refreshedShareURL("text"))
        host.loadViewIfNeeded()
        defer { host.controller?.suspendDiscovery() }
        let controller = try XCTUnwrap(host.controller)
        let web = try XCTUnwrap(host.view.subviews.compactMap { $0 as? WKWebView }.first)
        try await wait(controller, phases: ["completed"])
        XCTAssertEqual(controller.flow?.items.first?.content, "PC → Android 中文")

        let deadline = Date().addingTimeInterval(5)
        var page = ""
        while Date() < deadline {
            page = try await web.evaluateJavaScript("document.body.innerText") as? String ?? ""
            if page.contains("Share Complete"), page.contains("PC → Android 中文"), controller.shares.links.isEmpty { break }
            try await Task.sleep(nanoseconds: 50_000_000)
        }
        XCTAssertTrue(page.contains("Share Complete"))
        XCTAssertTrue(page.contains("PC → Android 中文"))
        XCTAssertTrue(controller.shares.links.isEmpty)

        let previousID = try XCTUnwrap(controller.flow?.id)
        host.acceptLink(try await refreshedShareURL("link"))
        try await wait(controller, phases: ["completed"], replacing: previousID)
        XCTAssertEqual(controller.flow?.items.first?.content, "https://example.com/?q=snapget")
        try await finish(controller)
        XCTAssertEqual(controller.flow?.id, previousID)
        XCTAssertEqual(controller.flow?.items.first?.content, "PC → Android 中文")
        try await finish(controller)
        XCTAssertNil(controller.flow)
    }

    func testNewShareFinishesWhilePreviousDownloadIsStillRunning() async throws {
        let (controller, _) = try await makeController()
        let firstLink = try Endpoint.shareLink(await refreshedShareURL("cancellation"))
        let secondLink = try Endpoint.shareLink(await refreshedShareURL("text"))
        _ = try await control("/pause-download")
        defer { Task { _ = try? await control("/resume-download") } }
        _ = try await controller.handle("receive", params: ["link": firstLink.jsonObject()])
        try await wait(controller, phases: ["receiving"])
        let previousID = try XCTUnwrap(controller.flow?.id)

        _ = try await controller.handle("receive", params: ["link": secondLink.jsonObject()])
        try await wait(controller, phases: ["completed"], replacing: previousID)
        try await finish(controller)
        XCTAssertEqual(controller.flow?.id, previousID)
        XCTAssertEqual(controller.flow?.phase, "receiving")
        _ = try await control("/resume-download")
        try await wait(controller, phases: ["completed"])
        try await finish(controller)
        XCTAssertNil(controller.flow)
    }

    func testUnifiedReceiveForEveryContentTypeAndPartialRetry() async throws {
        let (controller, endpoint) = try await makeController()
        for kind in ["text", "html", "link", "image", "file", "batch", "mixed", "partial"] {
            let state = try await control("/refresh/" + kind)
            let links = try XCTUnwrap(state["links"] as? [String: [String: String]])
            var link = endpoint
            link.sessionId = links[kind]?["sessionId"]
            link.optCode = links[kind]?["optCode"]
            _ = try await controller.handle("receive", params: ["link": link.jsonObject()])
            try await wait(controller, phases: [kind == "partial" ? "partial" : "completed"])
            let items = try XCTUnwrap(controller.flow?.items)
            XCTAssertEqual(items.count, ["batch", "mixed", "partial"].contains(kind) ? 2 : 1, kind)
            XCTAssertEqual(items[0].status, "completed", kind)
            if kind == "partial" {
                XCTAssertEqual(items[1].status, "failed")
                _ = try controller.completedItem(["flowId": try XCTUnwrap(controller.flow?.id), "index": items[0].index])
                _ = try await control("/restore/partial")
                _ = try await controller.handle("retryItem", params: [
                    "flowId": try XCTUnwrap(controller.flow?.id), "index": items[1].index,
                ])
                try await wait(controller, phases: ["partial"])
                XCTAssertEqual(controller.flow?.items[0].status, "completed")
                XCTAssertEqual(controller.flow?.items[1].status, "failed")
                XCTAssertTrue(controller.flow?.items[1].error?.contains("The share expired") == true)
            }
            for item in controller.flow?.items ?? [] where item.type == "file" && item.status == "completed" {
                let url = try controller.shares.file(XCTUnwrap(item.handle))
                XCTAssertEqual(try url.resourceValues(forKeys: [.fileSizeKey]).fileSize, Int(item.size_bytes))
            }
            try await finish(controller)
        }
    }

    func testCancelFeatureQueryThenStartFreshFlowIgnoresOldCallbacks() async throws {
        let (controller, endpoint) = try await makeController()
        let source = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString + ".bin")
        defer { try? FileManager.default.removeItem(at: source) }
        try Data([1, 2, 3]).write(to: source)
        try controller.accept([InstantSharePayloadEnvelope(payloadType: .file, textContent: nil, fileURL: source,
            filename: "cancel.bin", contentType: "application/octet-stream", fileSizeBytes: 3)])
        _ = try await control("/features/delayed")
        try await send(controller, endpoint: endpoint)
        try await wait(controller, phases: ["checking"])
        _ = try await controller.handle("cancel", params: ["flowId": try XCTUnwrap(controller.flow?.id)])
        XCTAssertEqual(controller.flow?.phase, "canceled")
        try await finish(controller)
        _ = try await controller.handle("dismiss", params: ["id": try XCTUnwrap(controller.shares.inbox.first?.id)])
        _ = try await control("/features/supported")
        try controller.accept([text("after-cancel")])
        try await send(controller, endpoint: endpoint)
        try await pair(controller)
        XCTAssertEqual(controller.flow?.phase, "completed")
    }

    func testTLSRejectsAnotherTrustedCertificate() async throws {
        let (controller, endpoint) = try await makeController()
        let client = TransferClient(identity: controller.trusts.identity, endpoint: endpoint, sessionID: UUID().uuidString)
        do {
            try await client.connect(certificate: controller.trusts.identity.selfCertificate())
            XCTFail("A different public key must not pass TLS pinning")
        } catch { /* Expected rejection at the TLS boundary. */ }
        client.cancel()
    }
}
