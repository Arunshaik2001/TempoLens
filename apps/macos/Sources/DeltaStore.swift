import Foundation
import SQLite3

enum DeltaPersistence {
    static let queue = DispatchQueue(label: "com.tempolens.sync-persistence", qos: .utility)
}

private let transient = unsafeBitCast(-1, to: sqlite3_destructor_type.self)

private struct DeltaHeader: Codable {
    let token: String?
    let name: String?
    let inventory: [InstalledApp]?
    let cursor: DeltaCursor?
}

final class DeltaStore {
    private var db: OpaquePointer?
    private var statements: [String: OpaquePointer] = [:]
    init(_ url: URL) throws {
        guard sqlite3_open(url.path, &db) == SQLITE_OK else { throw DeltaError.invalidResponse }
        try execute("PRAGMA journal_mode=WAL")
        try execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value BLOB NOT NULL)")
        try execute("CREATE TABLE IF NOT EXISTS local (key TEXT PRIMARY KEY, value BLOB NOT NULL)")
        try execute("CREATE TABLE IF NOT EXISTS icons (key TEXT PRIMARY KEY, value BLOB NOT NULL)")
        try execute("CREATE TABLE IF NOT EXISTS devices (key TEXT PRIMARY KEY, value BLOB NOT NULL)")
        try execute("CREATE TABLE IF NOT EXISTS remote (device TEXT NOT NULL, key TEXT NOT NULL, value BLOB NOT NULL, PRIMARY KEY(device,key))")
        try? FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: url.path)
    }
    deinit {
        for statement in statements.values { sqlite3_finalize(statement) }
        sqlite3_close(db)
    }
    private func execute(_ sql: String) throws {
        guard sqlite3_exec(db, sql, nil, nil, nil) == SQLITE_OK else { throw DeltaError.invalidResponse }
    }
    private func statement(_ sql: String) throws -> OpaquePointer {
        if let existing = statements[sql] {
            sqlite3_reset(existing)
            sqlite3_clear_bindings(existing)
            return existing
        }
        var result: OpaquePointer?
        guard sqlite3_prepare_v2(db, sql, -1, &result, nil) == SQLITE_OK, let result = result else {
            throw DeltaError.invalidResponse
        }
        statements[sql] = result
        return result
    }
    private func bind(_ text: String, _ index: Int32, _ stmt: OpaquePointer) {
        sqlite3_bind_text(stmt, index, text, -1, transient)
    }
    private func run(_ stmt: OpaquePointer) throws {
        guard sqlite3_step(stmt) == SQLITE_DONE else { throw DeltaError.invalidResponse }
    }
    private func put<T: Encodable>(_ table: String, _ key: String, _ value: T, device: String? = nil) throws {
        let data = try JSONEncoder().encode(value)
        let sql = device == nil ? "INSERT OR REPLACE INTO \(table)(key,value) VALUES(?,?)"
                               : "INSERT OR REPLACE INTO remote(device,key,value) VALUES(?,?,?)"
        let stmt = try statement(sql)
        var index: Int32 = 1
        if let device = device { bind(device, index, stmt); index += 1 }
        bind(key, index, stmt)
        data.withUnsafeBytes { _ = sqlite3_bind_blob(stmt, index + 1, $0.baseAddress, Int32($0.count), transient) }
        try run(stmt)
    }
    private func remove(_ table: String, _ key: String, device: String? = nil) throws {
        let sql = device == nil ? "DELETE FROM \(table) WHERE key=?" : "DELETE FROM remote WHERE device=? AND key=?"
        let stmt = try statement(sql)
        if let device = device { bind(device, 1, stmt); bind(key, 2, stmt) }
        else { bind(key, 1, stmt) }
        try run(stmt)
    }
    private func clearDevice(_ id: String) throws {
        let stmt = try statement("DELETE FROM remote WHERE device=?")
        bind(id, 1, stmt)
        try run(stmt)
    }
    private func rows<T: Decodable>(_ sql: String, as: T.Type, device: String? = nil) throws -> [String: T] {
        let stmt = try statement(sql)
        if let device = device { bind(device, 1, stmt) }
        var result: [String: T] = [:]
        while true {
            let status = sqlite3_step(stmt)
            if status == SQLITE_DONE { break }
            guard status == SQLITE_ROW, let key = sqlite3_column_text(stmt, 0),
                  let bytes = sqlite3_column_blob(stmt, 1) else { throw DeltaError.invalidResponse }
            let data = Data(bytes: bytes, count: Int(sqlite3_column_bytes(stmt, 1)))
            result[String(cString: key)] = try JSONDecoder().decode(T.self, from: data)
        }
        return result
    }
    func load() throws -> DeltaState? {
        let meta = try rows("SELECT key,value FROM meta", as: DeltaHeader.self)
        guard let header = meta["header"] else { return nil }
        var state = DeltaState(token: header.token, name: header.name,
            buckets: try rows("SELECT key,value FROM local", as: Bucket.self),
            iconHashes: try rows("SELECT key,value FROM icons", as: String.self),
            inventory: header.inventory, cursor: header.cursor,
            remote: try rows("SELECT key,value FROM devices", as: SyncDevice.self))
        for id in Array(state.remote.keys) {
            state.remote[id]?.buckets = try rows("SELECT key,value FROM remote WHERE device=?", as: Bucket.self, device: id)
        }
        return state
    }
    func commit(_ next: DeltaState, upload: DeltaUpload, response: DeltaResponse) throws {
        try execute("BEGIN IMMEDIATE")
        do {
            if upload.reset { try execute("DELETE FROM local"); try execute("DELETE FROM icons") }
            for key in upload.deleted { try remove("local", key) }
            for (key, bucket) in upload.buckets { try put("local", key, bucket) }
            for key in upload.removedIcons { try remove("icons", key) }
            for key in upload.icons.keys {
                if let hash = next.iconHashes[key] { try put("icons", key, hash) }
            }
            if response.reset { try execute("DELETE FROM devices"); try execute("DELETE FROM remote") }
            for id in response.removedDevices {
                try remove("devices", id); try clearDevice(id)
            }
            for patch in response.devices {
                if patch.reset { try clearDevice(patch.id) }
                if var device = next.remote[patch.id] {
                    device.buckets = [:]
                    try put("devices", patch.id, device)
                }
                for key in patch.deleted { try remove("remote", key, device: patch.id) }
                for (key, bucket) in patch.buckets { try put("remote", key, bucket, device: patch.id) }
            }
            try put("meta", "header", DeltaHeader(token: next.token, name: next.name,
                                                  inventory: next.inventory, cursor: next.cursor))
            try execute("COMMIT")
        } catch {
            try? execute("ROLLBACK")
            throw error
        }
    }
}
