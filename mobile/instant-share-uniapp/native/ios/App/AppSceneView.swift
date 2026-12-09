// Purpose: Route SwiftUI scene events to the existing native web host without recreating its session.
// Author: GPT-5 (Codex)
// Created: 2026-12-10

import SwiftUI
import UIKit

struct AppSceneView: View {
    @Environment(\.scenePhase) private var scenePhase
    @StateObject private var host = AppSceneController()

    var body: some View {
        WebHostView(controller: host.root)
            .ignoresSafeArea()
            .onChange(of: scenePhase) { host.updatePhase($0) }
            .onContinueUserActivity(NSUserActivityTypeBrowsingWeb) { activity in
                guard let url = activity.webpageURL else { return }
                host.root.acceptLink(url)
            }
    }
}

@MainActor
private final class AppSceneController: ObservableObject {
    let root = ShareWebViewController()

    init() {
        root.externalOpen = { url, completion in
            UIApplication.shared.open(url, options: [:], completionHandler: completion)
        }
    }

    func updatePhase(_ phase: ScenePhase) {
        switch phase {
        case .active: root.resume()
        case .background: root.controller?.suspendDiscovery()
        default: break
        }
    }
}

private struct WebHostView: UIViewControllerRepresentable {
    let controller: ShareWebViewController

    func makeUIViewController(context: Context) -> ShareWebViewController { controller }
    func updateUIViewController(_ controller: ShareWebViewController, context: Context) {}

    static func dismantleUIViewController(_ controller: ShareWebViewController, coordinator: ()) {
        controller.controller?.suspendDiscovery()
    }
}
