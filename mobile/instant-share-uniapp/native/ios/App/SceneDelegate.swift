// Purpose: Route cold and running links through the window lifecycle required by current iOS.
// Author: GPT-5 (Codex)
// Created: 2026-12-09

import UIKit

final class SceneDelegate: UIResponder, UIWindowSceneDelegate {
    var window: UIWindow?
    private var root: ShareWebViewController?

    func scene(_ scene: UIScene, willConnectTo session: UISceneSession,
               options connectionOptions: UIScene.ConnectionOptions) {
        guard let scene = scene as? UIWindowScene else { return }
        let window = UIWindow(windowScene: scene)
        if ProcessInfo.processInfo.environment["XCTestConfigurationFilePath"] != nil {
            window.rootViewController = UIViewController()
        } else {
            let root = ShareWebViewController()
            root.externalOpen = { url, completion in
                UIApplication.shared.open(url, options: [:], completionHandler: completion)
            }
            self.root = root
            window.rootViewController = root
            for activity in connectionOptions.userActivities { accept(activity) }
        }
        self.window = window
        window.makeKeyAndVisible()
    }

    func scene(_ scene: UIScene, continue userActivity: NSUserActivity) { accept(userActivity) }
    func sceneDidBecomeActive(_ scene: UIScene) { root?.resume() }
    func sceneDidEnterBackground(_ scene: UIScene) { root?.controller?.suspendDiscovery() }
    func sceneDidDisconnect(_ scene: UIScene) { root?.controller?.suspendDiscovery() }

    private func accept(_ activity: NSUserActivity) {
        guard activity.activityType == NSUserActivityTypeBrowsingWeb, let url = activity.webpageURL else { return }
        root?.acceptLink(url)
    }
}
