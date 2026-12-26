// Purpose: Connect the shared offline Vue interface to native iOS capabilities.
// Author: GPT-5 (Codex)
// Created: 2026-12-09

import UIKit
import WebKit
import UniformTypeIdentifiers

@MainActor
class ShareWebViewController: UIViewController, WKScriptMessageHandler, WKNavigationDelegate {
    private(set) var controller: SessionController?
    var externalOpen: ((URL, @escaping (Bool) -> Void) -> Void)?
    var onFinish: (() -> Void)?
    private var webView: WKWebView!
    private var picker: ContentPicker!
    private var pageReady = false
    private var scanning = false
    private var startupError: String?
    private var pendingLinks: [URL] = []

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = .systemBackground
        picker = ContentPicker(host: self)
        do {
            controller = SessionController(shares: try ShareStore(), trusts: TrustRepository())
            controller?.onEvent = { [weak self] event in self?.emit(event) }
        } catch { startupError = error.localizedDescription }

        let configuration = WKWebViewConfiguration()
        configuration.setURLSchemeHandler(OfflineResources(), forURLScheme: "snapget")
        configuration.websiteDataStore = .nonPersistent()
        configuration.userContentController.add(WeakMessageHandler(self), name: "snapget")
        configuration.userContentController.addUserScript(WKUserScript(source: """
            window.uni = { postMessage: function(message) {
              // WebKit drops nested Vue proxies; materialize the JSON bridge contract first.
              window.webkit.messageHandlers.snapget.postMessage(JSON.parse(JSON.stringify(message.data)));
            }};
            """, injectionTime: .atDocumentStart, forMainFrameOnly: true))
        webView = WKWebView(frame: .zero, configuration: configuration)
        webView.navigationDelegate = self
        webView.isOpaque = false
        webView.backgroundColor = .systemBackground
        webView.scrollView.contentInsetAdjustmentBehavior = .never
        #if DEBUG
        if #available(iOS 16.4, *) { webView.isInspectable = true }
        #endif
        webView.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(webView)
        NSLayoutConstraint.activate([
            webView.topAnchor.constraint(equalTo: view.topAnchor),
            webView.bottomAnchor.constraint(equalTo: view.bottomAnchor),
            webView.leadingAnchor.constraint(equalTo: view.leadingAnchor),
            webView.trailingAnchor.constraint(equalTo: view.trailingAnchor),
        ])
        webView.load(URLRequest(url: URL(string: "snapget://app/index.html")!))
        for url in pendingLinks { controller?.acceptLink(url) }
        pendingLinks = []
    }

    override func viewDidAppear(_ animated: Bool) {
        super.viewDidAppear(animated)
        resume()
    }

    func resume() {
        guard let controller else { return }
        Task {
            do {
                _ = try await controller.handle("snapshot", params: [:])
                if controller.flow == nil { _ = try await controller.handle("discover", params: [:]) }
            } catch { controller.shares.entryError = error.localizedDescription; controller.publish() }
        }
    }

    func acceptLink(_ url: URL) {
        if let controller { controller.acceptLink(url) }
        else { pendingLinks.append(url) }
    }

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, message.frameInfo.securityOrigin.protocol == "snapget",
              message.frameInfo.securityOrigin.host == "app",
              let request = message.body as? [String: Any],
              request["version"] as? Int == 1,
              let id = request["id"] as? String, !id.isEmpty, id.count <= 128,
              let method = request["method"] as? String, !method.isEmpty, method.count <= 64,
              let params = request["params"] as? [String: Any] else { return }
        Task {
            do {
                let result = try await dispatch(method, params: params)
                reply(id, result: .success(result))
            } catch { reply(id, result: .failure(error)) }
        }
    }

    private func dispatch(_ method: String, params: [String: Any]) async throws -> Any {
        guard let controller else { throw NativeFailure(message: startupError ?? "Could not start native sharing.") }
        if method == "status" { return ["available": true, "platform": "ios", "message": "iOS sharing is connected."] }
        if method == "setOverlayOpen" { return [:] }
        if method == "scanShareLink" {
            guard !scanning, presentedViewController == nil else { throw NativeFailure(message: "Finish scanning or choosing content first.") }
            scanning = true
            defer { scanning = false }
            let text = try await withCheckedThrowingContinuation { continuation in
                let scanner = ScannerViewController { continuation.resume(with: $0) }
                scanner.modalPresentationStyle = .fullScreen
                present(scanner, animated: true)
            }
            return ["text": text]
        }
        if method == "selectContent" {
            guard controller.shares.inbox.isEmpty else {
                throw NativeFailure(message: "Remove the pending item before choosing another.")
            }
            let content = try await picker.select(required(params, "source"))
            try controller.accept(content)
            return try controller.snapshot().jsonObject()
        }
        if method == "openLink" {
            let value = try required(params, "url")
            guard let url = URL(string: value), ["http", "https"].contains(url.scheme?.lowercased() ?? ""),
                  url.host != nil, url.user == nil, url.password == nil, let externalOpen else {
                throw NativeFailure(message: "Only HTTP and HTTPS links can be opened.")
            }
            let opened = await withCheckedContinuation { continuation in
                externalOpen(url) { continuation.resume(returning: $0) }
            }
            guard opened else { throw NativeFailure(message: "Could not open the link. Copy it and open it in your browser.") }
            return [:]
        }
        if ["copyItem", "shareItem", "previewItem"].contains(method) {
            let item = try controller.completedItem(params)
            if method == "previewItem" {
                guard item.type == "file", item.content_type.hasPrefix("image/"), let handle = item.handle else {
                    throw NativeFailure(message: "This type cannot be previewed in SnapGet.")
                }
                return ["url": try controller.shares.preview(handle)]
            }
            if method == "copyItem" {
                guard item.type != "file" else { throw NativeFailure(message: "Use the system share sheet for files.") }
                if item.type == "html" {
                    let html = Data((item.content ?? "").utf8)
                    let plain = (try? NSAttributedString(data: html,
                        options: [.documentType: NSAttributedString.DocumentType.html],
                        documentAttributes: nil).string) ?? item.content ?? ""
                    UIPasteboard.general.setItems([[UTType.html.identifier: html, UTType.utf8PlainText.identifier: plain]])
                } else { UIPasteboard.general.string = item.content ?? "" }
            } else {
                guard presentedViewController == nil else { throw NativeFailure(message: "Close the current share sheet first.") }
                let content: Any
                if item.type == "file", let handle = item.handle { content = try controller.shares.file(handle) }
                else if item.type == "html" {
                    content = HTMLShareItem(item.content ?? "")
                } else { content = item.content ?? "" }
                let sheet = UIActivityViewController(activityItems: [content], applicationActivities: nil)
                sheet.popoverPresentationController?.sourceView = view
                sheet.popoverPresentationController?.sourceRect = CGRect(x: view.bounds.midX, y: view.bounds.midY, width: 1, height: 1)
                present(sheet, animated: true)
            }
            return [:]
        }
        let snapshot = try await controller.handle(method, params: params)
        if method == "finish", snapshot.flow == nil { onFinish?() }
        return try snapshot.jsonObject()
    }

    private func reply(_ id: String, result: Result<Any, Error>) {
        var response: [String: Any] = ["version": 1, "id": id]
        switch result {
        case .success(let value): response["ok"] = true; response["result"] = value
        case .failure(let error):
            response["ok"] = false
            response["error"] = ["code": (error as? NativeFailure)?.code ?? "NATIVE_ERROR", "message": error.localizedDescription]
        }
        evaluate("window.SnapGetReceive", value: response)
    }

    private func emit(_ event: Any) {
        guard pageReady else { return }
        evaluate("window.SnapGetEvent", value: event)
    }

    private func evaluate(_ function: String, value: Any) {
        guard let data = try? JSONSerialization.data(withJSONObject: value, options: [.fragmentsAllowed]),
              let json = String(data: data, encoding: .utf8) else { return }
        webView.evaluateJavaScript("\(function) && \(function)(\(json));", completionHandler: nil)
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        pageReady = true
        controller?.publish()
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        let url = navigationAction.request.url
        let local = url?.scheme == "snapget" && url?.host == "app"
        // Sandboxed HTML result previews use about:srcdoc in an opaque child frame.
        let preview = navigationAction.targetFrame?.isMainFrame == false && url?.scheme == "about"
        decisionHandler(local || preview ? .allow : .cancel)
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        pageReady = false
        webView.reload()
    }
}

private final class WeakMessageHandler: NSObject, WKScriptMessageHandler {
    weak var target: WKScriptMessageHandler?
    init(_ target: WKScriptMessageHandler) { self.target = target }
    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        target?.userContentController(userContentController, didReceive: message)
    }
}

private final class HTMLShareItem: NSObject, UIActivityItemSource {
    let html: String
    init(_ html: String) { self.html = html }
    func activityViewControllerPlaceholderItem(_ activityViewController: UIActivityViewController) -> Any { html }
    func activityViewController(_ activityViewController: UIActivityViewController,
                                itemForActivityType activityType: UIActivity.ActivityType?) -> Any? { html }
    func activityViewController(_ activityViewController: UIActivityViewController,
                                dataTypeIdentifierForActivityType activityType: UIActivity.ActivityType?) -> String { UTType.html.identifier }
}
