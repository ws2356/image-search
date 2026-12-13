// Purpose: Verify the shipped shared page loads and communicates through the real WKWebView adapter.
// Author: GPT-5 (Codex)
// Created: 2026-12-09

import WebKit
import XCTest
@testable import SnapGet

@MainActor
final class OfflineHostTests: XCTestCase {
    func testBundledPageRendersAndConnectsToNativeBridge() async throws {
        let host = ShareWebViewController()
        host.loadViewIfNeeded()
        try await XCTUnwrap(host.controller).initialize()
        let webView = try XCTUnwrap(host.view.subviews.compactMap { $0 as? WKWebView }.first)
        let deadline = Date().addingTimeInterval(20)
        var text = ""
        while Date() < deadline {
            text = (try? await webView.evaluateJavaScript("document.body.innerText")) as? String ?? ""
            if text.contains("Send to Computer"), !text.contains("Connect to App") { break }
            try await Task.sleep(nanoseconds: 100_000_000)
        }
        XCTAssertTrue(text.contains("Send to Computer"), text)
        XCTAssertFalse(text.contains("Connect to App"), text)
        let bridge = try await webView.evaluateJavaScript("typeof window.SnapGetReceive")
        XCTAssertEqual(bridge as? String, "function")
    }
}
