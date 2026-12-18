import Foundation

struct Bucket: Codable, Equatable { var foreground: Double }
struct InstalledApp: Codable, Equatable { var id: String }
struct SyncDevice: Codable {
    var id: String
    var name: String
    var platform: String
    var buckets: [String: Bucket]
    var icons: [String: String]?
    var inventory: [InstalledApp]?
}
enum DeltaError: Error { case invalidResponse }
struct DeltaCursor: Codable, Equatable { let epoch: String; let revision: Int }
struct DeltaUpload {
    let reset: Bool
    let deleted: [String]
    let buckets: [String: Bucket]
    let removedIcons: [String]
    let icons: [String: String]
}
struct DeltaPatch {
    let id: String
    let reset: Bool
    let deleted: [String]
    let buckets: [String: Bucket]
}
struct DeltaResponse { let reset: Bool; let removedDevices: [String]; let devices: [DeltaPatch] }
struct DeltaState {
    var token: String?
    var name: String?
    var buckets: [String: Bucket]
    var iconHashes: [String: String]
    var inventory: [InstalledApp]?
    var cursor: DeltaCursor?
    var remote: [String: SyncDevice]
}

@main struct StoreTest {
    static func main() throws {
        let file = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString + ".sqlite")
        defer { for suffix in ["", "-wal", "-shm"] { try? FileManager.default.removeItem(atPath: file.path + suffix) } }
        let store = try DeltaStore(file)
        let state = DeltaState(token: "a", name: "Mac", buckets: ["one": Bucket(foreground: 1)],
            iconHashes: ["site": "hash"], inventory: [], cursor: DeltaCursor(epoch: "e", revision: 1),
            remote: ["remote": SyncDevice(id: "remote", name: "Ubuntu", platform: "Ubuntu",
                                          buckets: ["two": Bucket(foreground: 2)], icons: nil, inventory: [])])
        try store.commit(state, upload: DeltaUpload(reset: true, deleted: [], buckets: state.buckets,
            removedIcons: [], icons: ["site": "encoded"]),
            response: DeltaResponse(reset: true, removedDevices: [], devices: [
                DeltaPatch(id: "remote", reset: true, deleted: [], buckets: state.remote["remote"]!.buckets)]))
        let loaded = try store.load()!
        precondition(loaded.buckets["one"]?.foreground == 1)
        precondition(loaded.remote["remote"]?.buckets["two"]?.foreground == 2)
        var next = loaded
        next.token = "b"
        next.buckets = ["three": Bucket(foreground: 3)]
        next.remote = [:]
        try store.commit(next, upload: DeltaUpload(reset: false, deleted: ["one"], buckets: next.buckets,
            removedIcons: ["site"], icons: [:]),
            response: DeltaResponse(reset: false, removedDevices: ["remote"], devices: []))
        let final = try store.load()!
        precondition(final.buckets["one"] == nil && final.buckets["three"]?.foreground == 3)
        precondition(final.remote.isEmpty && final.iconHashes.isEmpty && final.token == "b")
        print("SQLite delta store passed")
    }
}
