// Purpose: Keep the iOS adapter aligned with the shared page's transfer contract.
// Author: GPT-5 (Codex)
// Created: 2026-12-09

import Foundation

struct NativeFailure: LocalizedError {
    var code = "NATIVE_ERROR"
    let message: String
    var errorDescription: String? { message }
}

struct Endpoint: Codable, Equatable {
    var id = ""
    var deviceId = ""
    var name = "Computer"
    var hosts: [String]
    var httpPort: Int
    var tlsPort: Int
    var version = ""
    var sessionId: String?
    var optCode: String?

    func validate() throws {
        guard !hosts.isEmpty, hosts.count <= 32,
              hosts.allSatisfy({ !$0.isEmpty && $0.count <= 256 &&
                  $0.rangeOfCharacter(from: CharacterSet(charactersIn: "/@?#[] \r\n")) == nil }),
              (1...65535).contains(httpPort), (1...65535).contains(tlsPort) else {
            throw NativeFailure(message: "Invalid computer address or port.")
        }
    }

    static func shareLink(_ url: URL) throws -> Endpoint {
        guard url.scheme == "https", url.host?.lowercased() == "dl.boldman.net",
              url.path.lowercased() == "/share", url.user == nil, url.password == nil,
              let components = URLComponents(url: url, resolvingAgainstBaseURL: false) else {
            throw NativeFailure(message: "Invalid SnapGet share link.")
        }
        func value(_ name: String) -> String {
            components.queryItems?.first(where: { $0.name == name })?.value ?? ""
        }
        var endpoint = Endpoint(
            hosts: value("ips").split(separator: ",").map { $0.trimmingCharacters(in: .whitespaces) },
            httpPort: Int(value("p")) ?? 0, tlsPort: Int(value("sp")) ?? 0
        )
        endpoint.sessionId = value("sid")
        endpoint.optCode = value("opt")
        endpoint.deviceId = value("did")
        try endpoint.validate()
        guard !value("sid").isEmpty, !value("opt").isEmpty else {
            throw NativeFailure(message: "The share link is incomplete.")
        }
        return endpoint
    }
}

extension Endpoint {
    init(from decoder: Decoder) throws {
        let values = try decoder.container(keyedBy: CodingKeys.self)
        id = try values.decodeIfPresent(String.self, forKey: .id) ?? ""
        deviceId = try values.decodeIfPresent(String.self, forKey: .deviceId) ?? ""
        name = try values.decodeIfPresent(String.self, forKey: .name) ?? "Computer"
        hosts = try values.decode([String].self, forKey: .hosts)
        httpPort = try values.decode(Int.self, forKey: .httpPort)
        tlsPort = try values.decode(Int.self, forKey: .tlsPort)
        version = try values.decodeIfPresent(String.self, forKey: .version) ?? ""
        sessionId = try values.decodeIfPresent(String.self, forKey: .sessionId)
        optCode = try values.decodeIfPresent(String.self, forKey: .optCode)
    }
}

struct OutboundFile: Codable {
    let handle: String
    let filename: String
    let contentType: String
    let sizeBytes: Int64
    var previewUrl: String?
    var previewText: String?
}

struct OutboundPayload: Codable {
    let id: String
    let type: String
    var text: String?
    var images: [OutboundFile]?
    var files: [OutboundFile]?
    var ignored = 0
    var attachments: [OutboundFile] { files ?? images ?? [] }
}

struct Peer: Codable {
    let deviceId: String
    let name: String
    var endpointId: String
}

struct ReceivedItem: Codable {
    let index: Int
    let type: String
    var filename: String
    var content_type: String
    var size_bytes: Int64
    var content: String?
    var status = "pending"
    var handle: String?
    var completed: Int64 = 0
    var total: Int64 = 0
    var error: String?

    static func manifest(_ data: Data) throws -> [ReceivedItem] {
        guard let json = try JSONSerialization.jsonObject(with: data) as? [String: Any],
              let count = integer(json["file_count"]), count > 0,
              let entries = json["files"] as? [[String: Any]], Int64(entries.count) == count else {
            throw NativeFailure(message: "The computer returned an invalid list of items.")
        }
        var indices = Set<Int>()
        return try entries.map { entry in
            guard let rawIndex = integer(entry["index"]), let index = Int(exactly: rawIndex),
                  index >= 0, indices.insert(index).inserted,
                  let type = entry["type"] as? String, ["file", "text", "html", "link"].contains(type),
                  entry["filename"] == nil || entry["filename"] is String,
                  entry["content_type"] == nil || entry["content_type"] is String,
                  type == "file" ? entry["content"] == nil : entry["content"] is String else {
                throw NativeFailure(message: "The computer returned invalid content or an invalid item index.")
            }
            guard let size = entry["size_bytes"] == nil ? 0 : integer(entry["size_bytes"]), size >= 0 else {
                throw NativeFailure(message: "The computer reported an invalid file size.")
            }
            return ReceivedItem(index: index, type: type,
                filename: entry["filename"] as? String ?? "",
                content_type: entry["content_type"] as? String ?? "",
                size_bytes: size, content: entry["content"] as? String, total: size)
        }
    }

    private static func integer(_ value: Any?) -> Int64? {
        guard let number = value as? NSNumber, CFGetTypeID(number) != CFBooleanGetTypeID(),
              number == NSNumber(value: number.int64Value) else { return nil }
        return number.int64Value
    }
}

struct TransferFlow: Codable {
    let id: String
    let mode: String
    var phase = "connecting"
    var name: String
    var message = ""
    var completed: Int64 = 0
    var total: Int64 = 0
    var sentItems = 0
    var itemCount = 0
    var trustInvalid = false
    var errorCode: String?
    var items: [ReceivedItem] = []
    var terminal: Bool { ["completed", "partial", "failed", "canceled"].contains(phase) }
}

struct Snapshot: Codable {
    var revision: Int
    let hasSucceeded: Bool
    let peers: [Peer]
    let devices: [Endpoint]
    let inbox: [OutboundPayload]
    let links: [String]
    let entryError: String
    let flow: TransferFlow?
}

extension Encodable {
    func jsonObject() throws -> Any {
        try JSONSerialization.jsonObject(with: JSONEncoder().encode(self))
    }
}

func decode<T: Decodable>(_ type: T.Type, from object: Any) throws -> T {
    try JSONDecoder().decode(type, from: JSONSerialization.data(withJSONObject: object))
}

func required(_ params: [String: Any], _ name: String) throws -> String {
    guard let value = params[name] as? String, !value.isEmpty else {
        throw NativeFailure(message: "Missing parameter: \(name)")
    }
    return value
}
