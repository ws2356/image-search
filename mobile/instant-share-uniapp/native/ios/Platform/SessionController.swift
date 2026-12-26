// Purpose: Preserve iOS transfer state across page reloads and keep lifecycle decisions outside the UI.
// Author: GPT-5 (Codex)
// Created: 2026-12-09

import Combine
import Common
import Foundation

@MainActor
final class SessionController {
    private final class Session {
        var state: TransferFlow
        let endpoint: Endpoint
        let payload: OutboundPayload?
        let client: TransferClient
        var operation: Task<Void, Never>?

        init(mode: String, endpoint: Endpoint, payload: OutboundPayload? = nil, client: TransferClient) {
            state = TransferFlow(id: UUID().uuidString, mode: mode, name: endpoint.name)
            self.endpoint = endpoint
            self.payload = payload
            self.client = client
        }
    }

    let shares: ShareStore
    let trusts: TrustRepository
    var onEvent: ((Any) -> Void)?
    private var revision = 0
    private var sessions: [Session] = []
    var flow: TransferFlow? { sessions.last?.state }
    var hasActiveTransfer: Bool { sessions.contains { !$0.state.terminal } }
    private var initialized = false
    private var initialization: Task<Void, Error>?
    private let browser = InstantShareMDNSBrowser()
    private var observation: AnyCancellable?
    private var devices: [Endpoint] = []

    init(shares: ShareStore, trusts: TrustRepository) {
        self.shares = shares
        self.trusts = trusts
        observation = browser.$discovered.sink { [weak self] computers in
            guard let self else { return }
            self.devices = computers.map {
                Endpoint(id: $0.id, deviceId: $0.deviceID, name: $0.name, hosts: $0.hosts,
                    httpPort: $0.port, tlsPort: $0.tlsPort, version: $0.protocolVersion ?? "")
            }
            self.publish()
        }
    }

    func initialize() async throws {
        guard !initialized else { return }
        if let initialization { return try await initialization.value }
        let initialization = Task { try await trusts.initialize() }
        self.initialization = initialization
        do {
            try await initialization.value
            initialized = true
            self.initialization = nil
        } catch {
            self.initialization = nil
            throw error
        }
    }

    func snapshot() -> Snapshot {
        revision += 1
        return Snapshot(revision: revision, hasSucceeded: trusts.defaults.bool(forKey: "snapget.uniapp.succeeded"),
            peers: trusts.peers, devices: devices, inbox: shares.inbox, links: shares.links,
            entryError: shares.entryError, flow: flow)
    }

    func publish() {
        if let event = try? snapshot().jsonObject() { onEvent?(event) }
    }

    func accept(_ envelopes: [InstantSharePayloadEnvelope]) throws {
        if try shares.accept(envelopes), sessions.count == 1, let session = sessions.last, session.state.terminal {
            try finish(session)
        }
        publish()
    }

    func acceptLink(_ url: URL) {
        do {
            _ = try Endpoint.shareLink(url)
            if !shares.links.contains(url.absoluteString) { shares.links.append(url.absoluteString) }
            shares.entryError = ""
        } catch { shares.entryError = error.localizedDescription }
        publish()
    }

    func suspendDiscovery() { Task { await browser.stopBrowsing() } }

    func cancelAll() {
        for session in sessions { cancel(session) }
        publish()
    }

    func handle(_ method: String, params: [String: Any]) async throws -> Snapshot {
        try await initialize()
        switch method {
        case "snapshot": break
        case "discover": await browser.startBrowsing()
        case "stopDiscovery": await browser.stopBrowsing()
        case "send":
            try requireIdle()
            let endpoint = try decode(Endpoint.self, from: params["device"] ?? [:])
            try endpoint.validate()
            guard let payload = shares.inbox.first(where: { $0.id == params["payloadId"] as? String }) else {
                throw NativeFailure(message: "The pending item is no longer available.")
            }
            beginSend(payload, endpoint: endpoint, pairAgain: false)
        case "confirmPin":
            let session = try requireSession(params)
            guard session.state.phase == "pin", session.operation == nil else { throw NativeFailure(message: "No share is waiting for a PIN.") }
            let pin = try required(params, "pin")
            guard pin.count == 4, pin.allSatisfy({ $0.isASCII && $0.isNumber }) else {
                throw NativeFailure(message: "Enter the four-digit PIN shown on your computer.")
            }
            launch(session) { [self] in
                let pem = try await session.client.confirm(pin)
                try Task.checkCancellation()
                let certificate = try await trusts.save(pem: pem, endpoint: session.endpoint)
                try await session.client.connect(certificate: certificate)
                try Task.checkCancellation()
                try await upload(session)
            }
        case "receive":
            let endpoint = try decode(Endpoint.self, from: params["link"] ?? [:])
            try endpoint.validate()
            guard let sessionID = endpoint.sessionId, !sessionID.isEmpty, let secret = endpoint.optCode, !secret.isEmpty else {
                throw NativeFailure(message: "The share details are incomplete. Scan the QR code again.")
            }
            if sessions.contains(where: { $0.endpoint.sessionId == sessionID }) { break }
            let client = TransferClient(identity: trusts.identity, endpoint: endpoint, sessionID: sessionID)
            let session = Session(mode: "receive", endpoint: endpoint, client: client)
            sessions.append(session)
            launch(session) { [self] in
                try await client.handshake(payloadType: "text")
                let pem = try await client.confirm(secret)
                try Task.checkCancellation()
                let certificate = try await trusts.save(pem: pem, endpoint: endpoint)
                try Task.checkCancellation()
                session.state.name = certificate.commonName ?? endpoint.name
                try await client.connect(certificate: certificate)
                let items = try await client.manifest()
                try Task.checkCancellation()
                session.state.items = items
                session.state.phase = "receiving"
                publish()
                for item in items {
                    try Task.checkCancellation()
                    await receiveItem(item.index, in: session)
                }
                completeReceive(session)
            }
        case "retrySend":
            let session = try requireSession(params)
            guard session.state.terminal, let payload = session.payload,
                  let position = sessions.firstIndex(where: { $0 === session }) else {
                throw NativeFailure(message: "This share cannot be sent again right now.")
            }
            session.client.cancel()
            beginSend(payload, endpoint: session.endpoint, pairAgain: params["pairAgain"] as? Bool == true, replacing: position)
        case "retryItem":
            let session = try requireSession(params)
            guard session.operation == nil, session.state.mode == "receive", session.state.phase == "partial",
                  let index = params["index"] as? Int,
                  session.state.items.contains(where: { $0.index == index && $0.status == "failed" }) else {
                throw NativeFailure(message: "This item cannot be retried right now.")
            }
            session.state.phase = "receiving"
            launch(session) { [self] in
                await receiveItem(index, in: session)
                completeReceive(session)
            }
        case "cancel":
            cancel(try requireSession(params))
        case "finish":
            try finish(requireSession(params), cancelActive: params["cancelActive"] as? Bool == true)
        case "forget":
            guard !hasActiveTransfer else { throw NativeFailure(message: "Finish the current transfer first.") }
            try await trusts.forget(required(params, "deviceId"))
        case "dismiss":
            let id = try required(params, "id")
            guard !sessions.contains(where: { $0.payload?.id == id }) else { throw NativeFailure(message: "Finish the current transfer first.") }
            shares.dismiss(id)
        case "dismissLink":
            let link = try required(params, "link")
            shares.links.removeAll { $0 == link }
        case "clearError": shares.entryError = ""
        default: throw NativeFailure(message: "Unknown native method: \(method)")
        }
        publish()
        return snapshot()
    }

    func completedItem(_ params: [String: Any]) throws -> ReceivedItem {
        let session = try requireSession(params)
        guard let index = params["index"] as? Int,
              let item = session.state.items.first(where: { $0.index == index && $0.status == "completed" }) else {
            throw NativeFailure(message: "This item is still being received.")
        }
        return item
    }

    private func beginSend(_ payload: OutboundPayload, endpoint: Endpoint, pairAgain: Bool, replacing position: Int? = nil) {
        let client = TransferClient(identity: trusts.identity, endpoint: endpoint, sessionID: UUID().uuidString)
        let session = Session(mode: "send", endpoint: endpoint, payload: payload, client: client)
        if let position { sessions[position] = session }
        else { sessions.append(session) }
        launch(session) { [self] in
            if payload.type == "file" { session.state.phase = "checking"; publish() }
            try await client.checkFeatures(payloadType: payload.type)
            try Task.checkCancellation()
            session.state.phase = "connecting"
            publish()
            if !pairAgain, let certificate = trusts.certificate(for: endpoint) {
                try await client.connect(certificate: certificate)
                try await upload(session)
            } else {
                try await client.handshake(payloadType: payload.type)
                try await client.requestPIN()
                try Task.checkCancellation()
                session.state.phase = "pin"
            }
        }
    }

    private func launch(_ session: Session, _ body: @escaping @MainActor () async throws -> Void) {
        session.operation = Task {
            do {
                try Task.checkCancellation()
                try await body()
            }
            catch {
                guard !Task.isCancelled else { return }
                let failure = error as? NativeFailure
                let wrongPIN: Bool
                if let trustError = error as? InstantShareTrustClientError,
                   case .httpError(_, let code, _) = trustError {
                    wrongPIN = ["INVALID_PIN", "INVALID_PAIRING_AUTH", "PAIRING_AUTH_INVALID", "PIN_MISMATCH", "PIN_MISMATCH_OR_REJECTED"].contains(code)
                } else { wrongPIN = false }
                if session.state.phase == "pin", wrongPIN {
                    session.state.message = "Incorrect PIN. Check the four-digit PIN on your computer and try again."
                } else {
                    session.state.phase = "failed"
                    session.state.message = error.localizedDescription
                    session.state.errorCode = failure?.code
                    session.state.trustInvalid = failure?.code == "TRUSTED_KEY_NOT_FOUND"
                }
            }
            guard !Task.isCancelled else { return }
            session.operation = nil
            publish()
        }
        publish()
    }

    private func upload(_ session: Session) async throws {
        try Task.checkCancellation()
        guard let payload = session.payload else { throw NativeFailure(message: "The pending item is no longer available.") }
        let client = session.client
        session.state.phase = "sending"
        session.state.message = ""
        publish()
        if payload.attachments.isEmpty { try await client.sendText(payload.text ?? "") }
        else {
            session.state.itemCount = payload.attachments.count
            for file in payload.attachments {
                try Task.checkCancellation()
                session.state.completed = 0
                session.state.total = file.sizeBytes
                publish()
                try await client.sendFile(file, url: shares.file(file.handle), count: payload.attachments.count,
                    image: payload.type == "image") { [weak self, weak session] completed, total in
                        Task { @MainActor in
                            guard let self, let session, session.state.phase == "sending" else { return }
                            session.state.completed = completed
                            session.state.total = total
                            self.publish()
                        }
                    }
                try Task.checkCancellation()
                session.state.sentItems += 1
                session.state.completed = file.sizeBytes
                publish()
            }
        }
        try Task.checkCancellation()
        trusts.defaults.set(true, forKey: "snapget.uniapp.succeeded")
        session.state.phase = "completed"
    }

    private func receiveItem(_ index: Int, in session: Session) async {
        guard let offset = session.state.items.firstIndex(where: { $0.index == index }) else { return }
        let item = session.state.items[offset]
        session.state.items[offset].status = "downloading"
        session.state.items[offset].error = nil
        publish()
        var handle: String?
        do {
            let allocation = try shares.allocate(filename: item.filename.isEmpty ? "content.txt" : item.filename)
            handle = allocation.0
            let size = try await session.client.download(item, destination: allocation.1) { [weak self, weak session] completed, total in
                Task { @MainActor in
                    guard let self, let session, session.state.items[offset].status == "downloading" else { return }
                    session.state.items[offset].completed = completed
                    session.state.items[offset].total = total
                    self.publish()
                }
            }
            try Task.checkCancellation()
            if item.type == "file" { session.state.items[offset].handle = allocation.0 }
            else { shares.remove(allocation.0) }
            session.state.items[offset].completed = size
            session.state.items[offset].total = size
            session.state.items[offset].status = "completed"
        } catch {
            if let handle { shares.remove(handle) }
            guard !Task.isCancelled else { return }
            session.state.items[offset].status = "failed"
            session.state.items[offset].error = error.localizedDescription
        }
        publish()
    }

    private func completeReceive(_ session: Session) {
        guard !Task.isCancelled else { return }
        let items = session.state.items
        if items.contains(where: { $0.status == "completed" }) {
            trusts.defaults.set(true, forKey: "snapget.uniapp.succeeded")
        }
        session.state.phase = items.allSatisfy { $0.status == "completed" } ? "completed" : "partial"
    }

    private func cancel(_ session: Session) {
        guard !session.state.terminal else { return }
        session.operation?.cancel()
        session.operation = nil
        session.client.cancel()
        session.state.phase = "canceled"
        session.state.message = "The computer may already have received the item. Check before sending again."
        for index in session.state.items.indices {
            if ["pending", "downloading"].contains(session.state.items[index].status) {
                session.state.items[index].status = "canceled"
            }
        }
    }

    private func finish(_ session: Session, cancelActive: Bool = false) throws {
        if cancelActive { cancel(session) }
        guard session.state.terminal else { throw NativeFailure(message: "Wait for the transfer to finish or cancel it first.") }
        session.client.cancel()
        if let payload = session.payload {
            let beforeUpload = ["PC_FEATURE_UNSUPPORTED", "PC_FEATURE_QUERY_FAILED"].contains(session.state.errorCode ?? "") ||
                session.state.phase == "canceled" && session.state.sentItems == 0 && payload.type == "file"
            if !beforeUpload { shares.dismiss(payload.id) }
        }
        // Completed receive files remain available to the share sheet until the 24-hour cleanup.
        sessions.removeAll { $0 === session }
    }

    private func requireIdle() throws {
        guard sessions.isEmpty else { throw NativeFailure(message: "Finish and close the current share first.") }
    }

    private func requireSession(_ params: [String: Any]) throws -> Session {
        let id = try required(params, "flowId")
        guard let session = sessions.first(where: { $0.state.id == id }) else {
            throw NativeFailure(message: "This session has ended.")
        }
        return session
    }
}
