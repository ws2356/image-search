// Purpose: Preserve SwiftUI scene restoration compatibility when upgrading the original SnapGet app.
// Author: GPT-5 (Codex)
// Created: 2026-12-10

import SwiftUI

@main
struct SnapGetApp: App {
    var body: some Scene {
        WindowGroup {
            if ProcessInfo.processInfo.environment["XCTestConfigurationFilePath"] != nil {
                Color.clear.ignoresSafeArea()
            } else {
                AppSceneView()
            }
        }
    }
}
