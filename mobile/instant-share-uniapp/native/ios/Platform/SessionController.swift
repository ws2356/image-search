// Purpose: Preserve iOS transfer state across page reloads and keep lifecycle decisions outside the UI.
// Author: GPT-5 (Codex)
// Created: 2026-12-09

import Combine
import Common
import Foundation

@MainActor
final class SessionController {
    let shares: ShareStore
    let trusts: TrustRepository
    var onEvent: ((Any) -> Void)?
    private var revision = 0
    private(set) var flow: TransferFlow?
    private var endpoint: Endpoint?
    private var payload: OutboundPayload?
    private var client: TransferClient?
    private var operation: Task<Void, Never>?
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
        if try shares.accept(envelopes), flow?.terminal == true { try finish() }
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
            try requireFlow(params)
            guard flow?.phase == "pin", operation == nil else { throw NativeFailure(message: "No share is waiting for a PIN.") }
            let pin = try required(params, "pin")
            guard pin.count == 4, pin.allSatisfy({ $0.isASCII && $0.isNumber }) else {
                throw NativeFailure(message: "Enter the four-digit PIN shown on your computer.")
            }
            launch { [self] in
                guard let client, let endpoint else { return }
                let pem = try await client.confirm(pin)
                try Task.checkCancellation()
                let certificate = try await trusts.save(pem: pem, endpoint: endpoint)
                try await client.connect(certificate: certificate)
                try Task.checkCancellation()
                try await upload()
            }
        case "receive":
            let endpoint = try decode(Endpoint.self, from: params["link"] ?? [:])
            try endpoint.validate()
            guard let sessionID = endpoint.sessionId, !sessionID.isEmpty, let secret = endpoint.optCode, !secret.isEmpty else {
                throw NativeFailure(message: "The share details are incomplete. Scan the QR code again.")
            }
            if flow != nil { try finish() }
            self.endpoint = endpoint
            payload = nil
            flow = TransferFlow(id: UUID().uuidString, mode: "receive", name: endpoint.name)
            client = TransferClient(identity: trusts.identity, endpoint: endpoint, sessionID: sessionID)
            launch { [self] in
                guard let client else { return }
                try await client.handshake(payloadType: "text")
                let pem = try await client.confirm(secret)
                try Task.checkCancellation()
                let certificate = try await trusts.save(pem: pem, endpoint: endpoint)
                flow?.name = certificate.commonName ?? endpoint.name
                try await client.connect(certificate: certificate)
                let items = try await client.manifest()
                try Task.checkCancellation()
                flow?.items = items
                flow?.phase = "receiving"
                publish()
                let indices = flow?.items.map(\.index) ?? []
                for index in indices {
                    try Task.checkCancellation()
                    await receiveItem(index)
                }
                completeReceive()
            }
        case "retrySend":
            try requireFlow(params)
            guard flow?.terminal == true, let payload, let endpoint else {
                throw NativeFailure(message: "This share cannot be sent again right now.")
            }
            client?.cancel()
            beginSend(payload, endpoint: endpoint, pairAgain: params["pairAgain"] as? Bool == true)
        case "retryItem":
            try requireFlow(params)
            guard operation == nil, flow?.mode == "receive", flow?.phase == "partial",
                  let index = params["index"] as? Int,
                  flow?.items.contains(where: { $0.index == index && $0.status == "failed" }) == true else {
                throw NativeFailure(message: "This item cannot be retried right now.")
            }
            flow?.phase = "receiving"
            launch { [self] in await receiveItem(index); completeReceive() }
        case "cancel":
            try requireFlow(params)
            operation?.cancel()
            operation = nil
            client?.cancel()
            flow?.phase = "canceled"
            flow?.message = "The computer may already have received the item. Check before sending again."
            if let items = flow?.items {
                flow?.items = items.map {
                    var item = $0
                    if ["pending", "downloading"].contains(item.status) { item.status = "canceled" }
                    return item
                }
            }
        case "finish":
            try requireFlow(params)
            try finish()
        case "forget":
            guard flow == nil || flow?.terminal == true else { throw NativeFailure(message: "Finish the current transfer first.") }
            try await trusts.forget(required(params, "deviceId"))
        case "dismiss":
            let id = try required(params, "id")
            guard payload?.id != id || flow == nil else { throw NativeFailure(message: "Finish the current transfer first.") }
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
        try requireFlow(params)
        guard let index = params["index"] as? Int,
              let item = flow?.items.first(where: { $0.index == index && $0.status == "completed" }) else {
            throw NativeFailure(message: "This item is still being received.")
        }
        return item
    }

    private func beginSend(_ payload: OutboundPayload, endpoint: Endpoint, pairAgain: Bool) {
        self.payload = payload
        self.endpoint = endpoint
        flow = TransferFlow(id: UUID().uuidString, mode: "send", name: endpoint.name)
        client = TransferClient(identity: trusts.identity, endpoint: endpoint, sessionID: UUID().uuidString)
        launch { [self] in
            guard let client else { return }
            if payload.type == "file" { flow?.phase = "checking"; publish() }
            try await client.checkFeatures(payloadType: payload.type)
            try Task.checkCancellation()
            flow?.phase = "connecting"
            publish()
            if !pairAgain, let certificate = trusts.certificate(for: endpoint) {
                try await client.connect(certificate: certificate)
                try await upload()
            } else {
                try await client.handshake(payloadType: payload.type)
                try await client.requestPIN()
                try Task.checkCancellation()
                flow?.phase = "pin"
            }
        }
    }

    private func launch(_ body: @escaping @MainActor () async throws -> Void) {
        let id = flow?.id
        operation = Task { [weak self] in
            guard let self else { return }
            do {
                try Task.checkCancellation()
                try await body()
            }
            catch {
                guard flow?.id == id, flow?.phase != "canceled", !Task.isCancelled else { return }
                let failure = error as? NativeFailure
                let wrongPIN: Bool
                if let trustError = error as? InstantShareTrustClientError,
                   case .httpError(_, let code, _) = trustError {
                    wrongPIN = ["INVALID_PIN", "INVALID_PAIRING_AUTH", "PAIRING_AUTH_INVALID", "PIN_MISMATCH", "PIN_MISMATCH_OR_REJECTED"].contains(code)
                } else { wrongPIN = false }
                if flow?.phase == "pin", wrongPIN {
                    flow?.message = "Incorrect PIN. Check the four-digit PIN on your computer and try again."
                } else {
                    flow?.phase = "failed"
                    flow?.message = error.localizedDescription
                    flow?.errorCode = failure?.code
                    flow?.trustInvalid = failure?.code == "TRUSTED_KEY_NOT_FOUND"
                }
            }
            guard flow?.id == id, flow?.phase != "canceled", !Task.isCancelled else { return }
            operation = nil
            publish()
        }
        publish()
    }

    private func upload() async throws {
        try Task.checkCancellation()
        guard let payload, let client else { throw NativeFailure(message: "The pending item is no longer available.") }
        flow?.phase = "sending"
        flow?.message = ""
        publish()
        let flowID = flow?.id
        if payload.attachments.isEmpty { try await client.sendText(payload.text ?? "") }
        else {
            flow?.itemCount = payload.attachments.count
            for file in payload.attachments {
                try Task.checkCancellation()
                flow?.completed = 0
                flow?.total = file.sizeBytes
                publish()
                try await client.sendFile(file, url: shares.file(file.handle), count: payload.attachments.count,
                    image: payload.type == "image") { [weak self] completed, total in
                        Task { @MainActor in
                            guard let self, self.flow?.id == flowID, self.flow?.phase == "sending" else { return }
                            self.flow?.completed = completed
                            self.flow?.total = total
                            self.publish()
                        }
                    }
                try Task.checkCancellation()
                flow?.sentItems += 1
                flow?.completed = file.sizeBytes
                publish()
            }
        }
        try Task.checkCancellation()
        trusts.defaults.set(true, forKey: "snapget.uniapp.succeeded")
        flow?.phase = "completed"
    }

    private func receiveItem(_ index: Int) async {
        guard let offset = flow?.items.firstIndex(where: { $0.index == index }),
              let item = flow?.items[offset], let client else { return }
        let flowID = flow?.id
        flow?.items[offset].status = "downloading"
        flow?.items[offset].error = nil
        publish()
        var handle: String?
        do {
            let allocation = try shares.allocate(filename: item.filename.isEmpty ? "content.txt" : item.filename)
            handle = allocation.0
            let size = try await client.download(item, destination: allocation.1) { [weak self] completed, total in
                Task { @MainActor in
                    guard let self, self.flow?.id == flowID, self.flow?.phase == "receiving" else { return }
                    self.flow?.items[offset].completed = completed
                    self.flow?.items[offset].total = total
                    self.publish()
                }
            }
            try Task.checkCancellation()
            guard flow?.id == flowID else { throw CancellationError() }
            if item.type == "file" { flow?.items[offset].handle = allocation.0 }
            else { shares.remove(allocation.0) }
            flow?.items[offset].completed = size
            flow?.items[offset].total = size
            flow?.items[offset].status = "completed"
        } catch {
            if let handle { shares.remove(handle) }
            guard !Task.isCancelled, flow?.id == flowID, flow?.phase != "canceled" else { return }
            flow?.items[offset].status = "failed"
            flow?.items[offset].error = error.localizedDescription
        }
        publish()
    }

    private func completeReceive() {
        guard flow?.phase != "canceled", !Task.isCancelled else { return }
        let items = flow?.items ?? []
        if items.contains(where: { $0.status == "completed" }) {
            trusts.defaults.set(true, forKey: "snapget.uniapp.succeeded")
        }
        flow?.phase = items.allSatisfy { $0.status == "completed" } ? "completed" : "partial"
    }

    private func finish() throws {
        guard flow?.terminal == true else { throw NativeFailure(message: "Wait for the transfer to finish or cancel it first.") }
        operation?.cancel()
        operation = nil
        client?.cancel()
        if let payload {
            let beforeUpload = ["PC_FEATURE_UNSUPPORTED", "PC_FEATURE_QUERY_FAILED"].contains(flow?.errorCode ?? "") ||
                flow?.phase == "canceled" && flow?.sentItems == 0 && payload.type == "file"
            if !beforeUpload { shares.dismiss(payload.id) }
        }
        // Completed receive files remain available to the share sheet until the 24-hour cleanup.
        flow = nil
        client = nil
        endpoint = nil
        payload = nil
    }

    private func requireIdle() throws {
        guard flow == nil, operation == nil else { throw NativeFailure(message: "Finish and close the current share first.") }
    }

    private func requireFlow(_ params: [String: Any]) throws {
        guard let flow, flow.id == (try required(params, "flowId")) else {
            throw NativeFailure(message: "This session has ended.")
        }
    }
}
