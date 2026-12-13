// Purpose: Return one camera QR result with explicit permission and cancellation handling.
// Author: GPT-5 (Codex)
// Created: 2026-12-09

@preconcurrency import AVFoundation
import UIKit

final class ScannerViewController: UIViewController, AVCaptureMetadataOutputObjectsDelegate {
    private let capture = AVCaptureSession()
    private let queue = DispatchQueue(label: "net.boldman.snapget.camera")
    private var preview: AVCaptureVideoPreviewLayer?
    private var completion: ((Result<String, Error>) -> Void)?

    init(completion: @escaping (Result<String, Error>) -> Void) {
        self.completion = completion
        super.init(nibName: nil, bundle: nil)
        isModalInPresentation = true
    }

    required init?(coder: NSCoder) { fatalError("init(coder:) has not been implemented") }

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = .black
        let cancel = UIButton(type: .system)
        cancel.setTitle("Cancel Scan", for: .normal)
        cancel.backgroundColor = .systemBackground
        cancel.layer.cornerRadius = 12
        cancel.addTarget(self, action: #selector(cancelScan), for: .touchUpInside)
        cancel.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(cancel)
        NSLayoutConstraint.activate([
            cancel.bottomAnchor.constraint(equalTo: view.safeAreaLayoutGuide.bottomAnchor, constant: -24),
            cancel.centerXAnchor.constraint(equalTo: view.centerXAnchor),
            cancel.widthAnchor.constraint(equalToConstant: 160),
            cancel.heightAnchor.constraint(equalToConstant: 48),
        ])
        let layer = AVCaptureVideoPreviewLayer(session: capture)
        layer.videoGravity = .resizeAspectFill
        view.layer.insertSublayer(layer, at: 0)
        preview = layer
        Task { await start() }
    }

    override func viewDidLayoutSubviews() {
        super.viewDidLayoutSubviews()
        preview?.frame = view.bounds
    }

    private func start() async {
        let allowed = await AVCaptureDevice.requestAccess(for: .video)
        guard completion != nil else { return }
        guard allowed else {
            finish(.failure(NativeFailure(code: "CAMERA_DENIED", message: "Camera access is disabled. Allow SnapGet to use the camera in system settings and try again.")))
            return
        }
        do {
            guard let camera = AVCaptureDevice.default(for: .video) else { throw NativeFailure(message: "This device has no available camera.") }
            let input = try AVCaptureDeviceInput(device: camera)
            let output = AVCaptureMetadataOutput()
            capture.beginConfiguration()
            guard capture.canAddInput(input), capture.canAddOutput(output) else {
                capture.commitConfiguration()
                throw NativeFailure(message: "Could not start the camera. Try again later.")
            }
            capture.addInput(input)
            capture.addOutput(output)
            output.setMetadataObjectsDelegate(self, queue: .main)
            output.metadataObjectTypes = [.qr]
            capture.commitConfiguration()
            queue.async { [capture] in capture.startRunning() }
        } catch { finish(.failure(error)) }
    }

    func metadataOutput(_ output: AVCaptureMetadataOutput, didOutput metadataObjects: [AVMetadataObject],
                        from connection: AVCaptureConnection) {
        if let result = metadataObjects.compactMap({ ($0 as? AVMetadataMachineReadableCodeObject)?.stringValue }).first {
            finish(.success(result))
        }
    }

    @objc private func cancelScan() { finish(.failure(NativeFailure(code: "SCAN_CANCELED", message: "QR scan was canceled."))) }

    private func finish(_ result: Result<String, Error>) {
        guard let callback = completion else { return }
        completion = nil
        queue.async { [capture] in capture.stopRunning() }
        dismiss(animated: true) { callback(result) }
    }
}
