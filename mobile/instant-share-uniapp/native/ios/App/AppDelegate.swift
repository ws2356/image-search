// Purpose: Own the iOS app window and route cold or running universal links into the shared interface.
// Author: GPT-5 (Codex)
// Created: 2026-12-09

import UIKit

@main
final class AppDelegate: UIResponder, UIApplicationDelegate {
    var window: UIWindow?
    private var root: ShareWebViewController?

    func application(_ application: UIApplication, didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]?) -> Bool {
        let root = ShareWebViewController()
        root.externalOpen = { url, completion in UIApplication.shared.open(url, options: [:], completionHandler: completion) }
        self.root = root
        let window = UIWindow(frame: UIScreen.main.bounds)
        window.rootViewController = root
        window.makeKeyAndVisible()
        self.window = window
        if let activities = launchOptions?[.userActivityDictionary] as? [String: Any] {
            for activity in activities.values.compactMap({ $0 as? NSUserActivity }) {
                if let url = activity.webpageURL { root.acceptLink(url) }
            }
        }
        return true
    }

    func application(_ application: UIApplication, continue userActivity: NSUserActivity,
                     restorationHandler: @escaping ([UIUserActivityRestoring]?) -> Void) -> Bool {
        guard userActivity.activityType == NSUserActivityTypeBrowsingWeb, let url = userActivity.webpageURL else { return false }
        root?.acceptLink(url)
        return true
    }

    func applicationDidBecomeActive(_ application: UIApplication) { root?.resume() }
    func applicationDidEnterBackground(_ application: UIApplication) { root?.controller?.suspendDiscovery() }
}
