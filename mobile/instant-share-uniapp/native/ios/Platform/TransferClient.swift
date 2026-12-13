// Purpose: Stream signed LAN transfers through a flow-specific, pinned TLS session.
// Author: GPT-5 (Codex)
// Created: 2026-12-09

import Common
import Foundation
import Security

final class PinnedTransport: NSObject, URLSessionTaskDelegate, URLSessionDownloadDelegate, @unchecked Sendable {
    private let certificate: SecCertificate?
    private let progressLock = NSLock()
    private var progressCallback: (@Sendable (Int64, Int64) -> Void)?
    private var lastProgress: TimeInterval = 0
    var progress: (@Sendable (Int64, Int64) -> Void)? {
        get { progressLock.lock(); defer { progressLock.unlock() }; return progressCallback }
        set { progressLock.lock(); defer { progressLock.unlock() }; progressCallback = newValue; lastProgress = 0 }
    }
    lazy var session: URLSession = {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.timeoutIntervalForRequest = 30
        configuration.timeoutIntervalForResource = 3600
        configuration.urlCache = nil
        configuration.httpCookieStorage = nil
        return URLSession(configuration: configuration, delegate: self, delegateQueue: nil)
    }()

    init(certificate: SecCertificate? = nil) { self.certificate = certificate }

    func cancel() { session.invalidateAndCancel() }

    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didReceive challenge: URLAuthenticationChallenge,
                    completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        guard challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust else {
            completionHandler(.performDefaultHandling, nil)
            return
        }
        guard let expected = certificate, let trust = challenge.protectionSpace.serverTrust,
              let actual = (SecTrustCopyCertificateChain(trust) as? [SecCertificate])?.first,
              let expectedKey = SecCertificateCopyKey(expected), let actualKey = SecCertificateCopyKey(actual),
              let expectedBytes = SecKeyCopyExternalRepresentation(expectedKey, nil) as Data?,
              let actualBytes = SecKeyCopyExternalRepresentation(actualKey, nil) as Data?,
              expectedBytes == actualBytes else {
            completionHandler(.cancelAuthenticationChallenge, nil)
            return
        }
        SecTrustSetPolicies(trust, SecPolicyCreateBasicX509())
        SecTrustSetAnchorCertificates(trust, [actual] as CFArray)
        SecTrustSetAnchorCertificatesOnly(trust, true)
        guard SecTrustEvaluateWithError(trust, nil) else {
            completionHandler(.cancelAuthenticationChallenge, nil)
            return
        }
        completionHandler(.useCredential, URLCredential(trust: trust))
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didSendBodyData bytesSent: Int64,
                    totalBytesSent: Int64, totalBytesExpectedToSend: Int64) {
        report(totalBytesSent, max(0, totalBytesExpectedToSend))
    }

    func urlSession(_ session: URLSession, downloadTask: URLSessionDownloadTask, didWriteData bytesWritten: Int64,
                    totalBytesWritten: Int64, totalBytesExpectedToWrite: Int64) {
        report(totalBytesWritten, max(0, totalBytesExpectedToWrite))
    }

    func urlSession(_ session: URLSession, downloadTask: URLSessionDownloadTask, didFinishDownloadingTo location: URL) {}

    private func report(_ completed: Int64, _ total: Int64) {
        progressLock.lock()
        let now = Date.timeIntervalSinceReferenceDate
        let callback = completed == total || now - lastProgress >= 0.1 ? progressCallback : nil
        if callback != nil { lastProgress = now }
        progressLock.unlock()
        callback?(completed, total)
    }
}

@MainActor
final class TransferClient {
    private let identity: AppIdentityProviding
    private let endpoint: Endpoint
    private let sessionID: String
    private let correlationID = UUID().uuidString
    private let http = PinnedTransport()
    private var tls: PinnedTransport?
    private var host: String?
    private var trust: InstantShareTrustClient?

    init(identity: AppIdentityProviding, endpoint: Endpoint, sessionID: String) {
        self.identity = identity
        self.endpoint = endpoint
        self.sessionID = sessionID
    }

    deinit {
        http.cancel()
        tls?.cancel()
    }

    func cancel() {
        http.cancel()
        tls?.cancel()
    }

    func checkFeatures(payloadType: String) async throws {
        guard payloadType == "file" else { return }
        let feature = "mobile_to_pc.file_upload"
        var lastError: Error?
        for host in endpoint.hosts {
            try Task.checkCancellation()
            var request = URLRequest(url: try url(host: host, tls: false, path: "/features"))
            request.url = URL(string: request.url!.absoluteString + "?feature=\(feature)")
            request.timeoutInterval = 5
            let data: Data
            let response: URLResponse
            do { (data, response) = try await http.session.data(for: request) }
            catch {
                try Task.checkCancellation()
                lastError = error
                continue
            }
            let code = (response as? HTTPURLResponse)?.statusCode ?? 0
            if code == 404 || code == 405 { throw unsupported() }
            guard code == 200,
                  let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                  let features = json["features"] as? [String: Any] else { throw queryFailed() }
            guard let raw = features[feature] else { throw unsupported() }
            guard let value = raw as? NSNumber, CFGetTypeID(value) == CFBooleanGetTypeID() else { throw queryFailed() }
            guard value.boolValue else { throw unsupported() }
            return
        }
        _ = lastError
        throw queryFailed()
    }

    func handshake(payloadType: String) async throws {
        let trust = InstantShareTrustClient(trustSessionManager: InstantShareTrustSessionManager(),
            urlSession: http.session, timeoutInterval: 5)
        self.trust = trust
        _ = try await trust.handshake(hosts: endpoint.hosts, port: endpoint.httpPort,
            sessionID: sessionID, correlationID: correlationID, payloadClass: payloadType,
            targetIntent: ["image", "file"].contains(payloadType) ? "clipboard_or_file" : "clipboard_only")
    }

    func requestPIN() async throws {
        guard let trust else { throw NativeFailure(message: "Start pairing again.") }
        try await trust.apply(hosts: endpoint.hosts, port: endpoint.httpPort,
            sessionID: sessionID, correlationID: correlationID)
    }

    func confirm(_ secret: String) async throws -> String {
        guard let trust else { throw NativeFailure(message: "Start pairing again.") }
        guard let pem = try await trust.confirm(hosts: endpoint.hosts, port: endpoint.httpPort,
            sessionID: sessionID, correlationID: correlationID, pinCode: secret,
            deviceCertificatePEM: identity.selfCertificatePEM()) else {
            throw NativeFailure(message: "The computer did not return a pairing certificate.")
        }
        return pem
    }

    func connect(certificate: SecCertificate) async throws {
        let transport = PinnedTransport(certificate: certificate)
        tls = transport
        // Probe TLS without sending content; only this side-effect-free step may fall back to another address.
        var lastError: Error?
        for host in endpoint.hosts {
            try Task.checkCancellation()
            var request = URLRequest(url: try url(host: host, tls: true, path: "", api: false))
            request.timeoutInterval = 5
            do {
                _ = try await transport.session.data(for: request)
                self.host = host
                return
            } catch {
                try Task.checkCancellation()
                lastError = error
            }
        }
        throw lastError ?? NativeFailure(message: "Could not connect to the paired computer.")
    }

    func sendText(_ text: String) async throws {
        var request = try await signedRequest(path: "/transfer/text")
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try JSONSerialization.data(withJSONObject: ["text_utf8": text])
        let (data, response) = try await transport().session.data(for: request)
        try check(response, data: data)
        try delivered(data)
    }

    func sendFile(_ file: OutboundFile, url: URL, count: Int, image: Bool,
                  progress: @escaping @Sendable (Int64, Int64) -> Void) async throws {
        var request = try await signedRequest(path: image ? "/transfer/image" : "/transfer/file")
        request.setValue(file.contentType, forHTTPHeaderField: "Content-Type")
        request.setValue(String(count), forHTTPHeaderField: image ? "X-Image-Count" : "X-File-Count")
        request.setValue(file.filename.addingPercentEncoding(withAllowedCharacters: .alphanumerics),
            forHTTPHeaderField: "X-Instant-Share-Filename-Encoded")
        let transport = try transport()
        transport.progress = progress
        defer { transport.progress = nil }
        let (data, response) = try await transport.session.upload(for: request, fromFile: url)
        try check(response, data: data)
        try delivered(data)
    }

    func manifest() async throws -> [ReceivedItem] {
        let request = try await signedRequest(path: "/transfer/manifest")
        let (data, response) = try await transport().session.data(for: request)
        try check(response, data: data)
        return try ReceivedItem.manifest(data)
    }

    func download(_ item: ReceivedItem, destination: URL,
                  progress: @escaping @Sendable (Int64, Int64) -> Void) async throws -> Int64 {
        let request = try await signedRequest(path: "/transfer/download/\(item.index)")
        let transport = try transport()
        transport.progress = progress
        defer { transport.progress = nil }
        let (temporary, response) = try await transport.session.download(for: request)
        defer { try? FileManager.default.removeItem(at: temporary) }
        try check(response, data: Data())
        let size = Int64(try temporary.resourceValues(forKeys: [.fileSizeKey]).fileSize ?? 0)
        if item.type == "file", item.size_bytes > 0, size != item.size_bytes {
            throw NativeFailure(message: "The received file size does not match the expected size.")
        }
        if item.type != "file", try Data(contentsOf: temporary) != Data((item.content ?? "").utf8) {
            throw NativeFailure(message: "The received content does not match the expected content.")
        }
        try FileManager.default.moveItem(at: temporary, to: destination)
        return size
    }

    private func signedRequest(path: String) async throws -> URLRequest {
        guard let host else { throw NativeFailure(message: "Connect to a computer first.") }
        var request = URLRequest(url: try url(host: host, tls: true, path: path))
        request.httpMethod = "POST"
        request.setValue(sessionID, forHTTPHeaderField: "X-Session-Id")
        request.setValue(correlationID, forHTTPHeaderField: "X-Correlation-Id")
        let signature = try await identity.signSessionID(sessionID)
        request.setValue(signature.signature, forHTTPHeaderField: "X-Session-Signature")
        request.setValue(signature.algorithm, forHTTPHeaderField: "X-Session-Signature-Alg")
        request.setValue(try await identity.deviceUUID(), forHTTPHeaderField: "X-Peer-Device-Id")
        return request
    }

    private func transport() throws -> PinnedTransport {
        guard let tls else { throw NativeFailure(message: "A secure connection has not been established.") }
        return tls
    }

    private func url(host: String, tls: Bool, path: String, api: Bool = true) throws -> URL {
        var components = URLComponents()
        components.scheme = tls ? "https" : "http"
        components.host = host.contains(":") ? "[\(host)]" : host
        components.port = tls ? endpoint.tlsPort : endpoint.httpPort
        components.path = (api ? "/api/instant-share/v1" : "") + (path.isEmpty && !api ? "/" : path)
        guard let url = components.url else { throw NativeFailure(message: "Invalid computer address.") }
        return url
    }

    private func check(_ response: URLResponse, data: Data) throws {
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        guard status == 200 else {
            let json = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any]
            let code = json?["error_code"] as? String ?? (status == 403 ? "TRUSTED_KEY_NOT_FOUND" : "HTTP_\(status)")
            let message: String
            switch (code, status) {
            case ("PIN_MISMATCH_OR_REJECTED", _):
                message = "Incorrect PIN. Check the PIN or share link on your computer."
            case ("TRUSTED_KEY_NOT_FOUND", _), ("TRUST_REQUIRED", _):
                message = "The computer could not verify this device. Pair again and try again."
            case ("RECEIVER_BUSY_MAX_SESSIONS", _):
                message = "The computer is busy. Try again shortly."
            case ("SESSION_NOT_FOUND", _), (_, 404), (_, 410):
                message = "The share expired or its content is unavailable. Create a new share on your computer."
            default:
                message = "The computer returned an error (HTTP \(status), \(code))."
            }
            throw NativeFailure(code: code, message: message)
        }
    }

    private func delivered(_ data: Data) throws {
        guard let json = try JSONSerialization.jsonObject(with: data) as? [String: Any],
              let accepted = json["accepted"] as? NSNumber,
              CFGetTypeID(accepted) == CFBooleanGetTypeID(), accepted.boolValue else {
            throw NativeFailure(message: "The computer did not confirm receipt. Check whether it received the item.")
        }
    }

    private func unsupported() -> NativeFailure {
        NativeFailure(code: "PC_FEATURE_UNSUPPORTED", message: "\(endpoint.name) can’t receive this file type. Update SnapGet on the computer and try again.")
    }

    private func queryFailed() -> NativeFailure {
        NativeFailure(code: "PC_FEATURE_QUERY_FAILED", message: "Could not check compatibility with \(endpoint.name). Check the connection and try again.")
    }
}
