// Purpose: Reuse the installed iOS identity while keeping endpoint metadata separate from Keychain trust.
// Author: GPT-5 (Codex)
// Created: 2026-12-09

import Common
import Foundation
import Security

@MainActor
final class TrustRepository {
    let identity: KeychainAppIdentityProvider
    let defaults: UserDefaults
    private(set) var peers: [Peer] = []
    private var certificates: [String: SecCertificate] = [:]

    init() {
        defaults = UserDefaults(suiteName: "group.net.boldman.common") ?? .standard
        identity = KeychainAppIdentityProvider(localDeviceIdentifierProvider: LocalDeviceIdentifierStore(
            userDefaults: defaults, installIDKey: LocalDeviceIdentifierStore.installIDKey,
            deviceUUIDKey: LocalDeviceIdentifierStore.deviceUUIDKey), userDefaults: defaults)
    }

    func initialize() async throws {
        // Preserve existing shared identities when replacing the old app, even if its usage flag differs.
        if (try? await identity.selfCertificate()) != nil { defaults.set(true, forKey: "hasLaunchedKey") }
        try await identity.initialize()
        try await reload()
    }

    func reload() async throws {
        let loaded = try await identity.loadAllPeerCertificates()
        let endpoints = defaults.dictionary(forKey: "snapget.uniapp.endpoints") as? [String: String] ?? [:]
        certificates = [:]
        peers = loaded.compactMap { certificate in
            guard let id = certificate.deviceUUIDFromExtension(KeychainAppIdentityProvider.deviceIdOID) else { return nil }
            certificates[id] = certificate
            return Peer(deviceId: id, name: certificate.commonName ?? "Computer", endpointId: endpoints[id] ?? "")
        }.sorted { $0.name.localizedCaseInsensitiveCompare($1.name) == .orderedAscending }
    }

    func certificate(for endpoint: Endpoint) -> SecCertificate? {
        if !endpoint.deviceId.isEmpty { return certificates[endpoint.deviceId] }
        guard let peer = peers.first(where: { !$0.endpointId.isEmpty && $0.endpointId == endpoint.id }) else { return nil }
        return certificates[peer.deviceId]
    }

    func save(pem: String, endpoint: Endpoint) async throws -> SecCertificate {
        let raw = pem.replacingOccurrences(of: "-----BEGIN CERTIFICATE-----", with: "")
            .replacingOccurrences(of: "-----END CERTIFICATE-----", with: "")
            .components(separatedBy: .whitespacesAndNewlines).joined()
        guard let data = Data(base64Encoded: raw), let certificate = SecCertificateCreateWithData(nil, data as CFData),
              let id = certificate.deviceUUIDFromExtension(KeychainAppIdentityProvider.deviceIdOID),
              endpoint.deviceId.isEmpty || endpoint.deviceId == id else {
            throw NativeFailure(message: "The computer’s certificate or device ID does not match.")
        }
        try await identity.importPeerCertificate(certificate)
        if !endpoint.id.isEmpty {
            var endpoints = defaults.dictionary(forKey: "snapget.uniapp.endpoints") as? [String: String] ?? [:]
            endpoints[id] = endpoint.id
            defaults.set(endpoints, forKey: "snapget.uniapp.endpoints")
        }
        try await reload()
        return certificate
    }

    func forget(_ id: String) async throws {
        guard let certificate = certificates[id], let hash = certificate.publicKeyHash else {
            throw NativeFailure(message: "Could not find this trusted computer.")
        }
        try await identity.deletePeerCertificate(forPubkeyHash: hash)
        var endpoints = defaults.dictionary(forKey: "snapget.uniapp.endpoints") as? [String: String] ?? [:]
        endpoints.removeValue(forKey: id)
        defaults.set(endpoints, forKey: "snapget.uniapp.endpoints")
        try await reload()
    }
}
