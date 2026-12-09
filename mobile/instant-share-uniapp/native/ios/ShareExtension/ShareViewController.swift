// Purpose: Send external app attachments directly through the shared SnapGet interface inside a share extension.
// Author: GPT-5 (Codex)
// Created: 2026-12-09

import UIKit

final class ShareViewController: UIViewController {
    private var child: ShareWebViewController?
    private var extraction: Task<Void, Never>?

    override func viewDidLoad() {
        super.viewDidLoad()
        isModalInPresentation = true
        let close = UIButton(type: .system)
        close.setTitle("关闭", for: .normal)
        close.addTarget(self, action: #selector(closeShare), for: .touchUpInside)
        close.translatesAutoresizingMaskIntoConstraints = false
        view.backgroundColor = .systemBackground
        view.addSubview(close)
        let child = ShareWebViewController()
        self.child = child
        child.onFinish = { [weak self] in self?.complete() }
        child.externalOpen = { [weak self] url, completion in
            guard let context = self?.extensionContext else { completion(false); return }
            context.open(url, completionHandler: completion)
        }
        addChild(child)
        view.addSubview(child.view)
        child.view.translatesAutoresizingMaskIntoConstraints = false
        NSLayoutConstraint.activate([
            close.topAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor),
            close.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -20),
            close.heightAnchor.constraint(equalToConstant: 36),
            child.view.topAnchor.constraint(equalTo: close.bottomAnchor),
            child.view.bottomAnchor.constraint(equalTo: view.bottomAnchor),
            child.view.leadingAnchor.constraint(equalTo: view.leadingAnchor),
            child.view.trailingAnchor.constraint(equalTo: view.trailingAnchor),
        ])
        child.didMove(toParent: self)
        extraction = Task { [weak self] in
            guard let self else { return }
            do {
                let content = try await InstantSharePayloadExtractor.extract(
                    from: extensionContext?.inputItems as? [NSExtensionItem] ?? [])
                defer { InstantSharePayloadExtractor.removeTemporaryFiles(content.compactMap(\.fileURL)) }
                try Task.checkCancellation()
                try child.controller?.accept(content)
            } catch {
                guard !Task.isCancelled else { return }
                child.controller?.shares.entryError = error.localizedDescription
                child.controller?.publish()
            }
        }
    }

    @objc private func closeShare() {
        if let flow = child?.controller?.flow, !flow.terminal {
            let alert = UIAlertController(title: "取消当前分享？", message: "电脑可能已收到正在发送的内容，重新发送前请先核对。", preferredStyle: .alert)
            alert.addAction(UIAlertAction(title: "继续保留", style: .cancel))
            alert.addAction(UIAlertAction(title: "取消分享并关闭", style: .destructive) { [weak self] _ in
                Task { @MainActor in
                    _ = try? await self?.child?.controller?.handle("cancel", params: ["flowId": flow.id])
                    self?.complete()
                }
            })
            present(alert, animated: true)
        } else { complete() }
    }

    private func complete() {
        extraction?.cancel()
        child?.controller?.suspendDiscovery()
        extensionContext?.completeRequest(returningItems: nil)
    }
}
