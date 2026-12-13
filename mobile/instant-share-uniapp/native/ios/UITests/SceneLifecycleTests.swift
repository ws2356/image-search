// Purpose: Catch restored-scene black screens and crashes across real app lifecycle transitions.
// Author: GPT-5 (Codex)
// Created: 2026-12-10

import XCTest

@MainActor
final class SceneLifecycleTests: XCTestCase {
    func testHomepageSurvivesBackgroundAndRelaunch() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launch()
        assertHomepage(app)

        for _ in 0..<2 {
            XCUIDevice.shared.press(.home)
            XCTAssertTrue(app.wait(for: .runningBackground, timeout: 10))
            app.activate()
            assertHomepage(app)
        }

        app.terminate()
        app.launch()
        assertHomepage(app)
    }

    private func assertHomepage(_ app: XCUIApplication) {
        let scan = app.webViews.buttons.matching(
            NSPredicate(format: "label CONTAINS %@", "Scan QR Code")
        ).firstMatch
        XCTAssertTrue(scan.waitForExistence(timeout: 20), "The offline homepage must load in the restored scene.")
        XCTAssertEqual(app.state, .runningForeground)
    }
}
