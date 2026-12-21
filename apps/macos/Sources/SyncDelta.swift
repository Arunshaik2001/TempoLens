import Foundation
import CryptoKit
import zlib

struct DeltaCursor: Codable, Equatable {
    let epoch: String
    let revision: Int
}
struct DeltaUpload: Codable {
    let id: String
    let name: String
    let platform: String
    let reset: Bool
    let base: String?
    let next: String
    let buckets: [String: Bucket]
    let deleted: [String]
    let icons: [String: String]
    let removedIcons: [String]
    let inventory: [InstalledApp]?
}
struct DeltaRequest: Codable {
    let version: Int
    let cursor: DeltaCursor?
    let device: DeltaUpload
}
struct DeltaPatch: Codable {
    let id: String
    let name: String
    let platform: String
    let reset: Bool
    let buckets: [String: Bucket]
    let deleted: [String]
    let icons: [String: String]
    let removedIcons: [String]
    let inventory: [InstalledApp]?
}
struct DeltaResponse: Codable {
    let version: Int
    let cursor: DeltaCursor
    let reset: Bool
    let devices: [DeltaPatch]
    let removedDevices: [String]
}
struct DeltaState: Codable {
    var token: String?
    var name: String?
    var buckets: [String: Bucket] = [:]
    var iconHashes: [String: String] = [:]
    var inventory: [InstalledApp]?
    var cursor: DeltaCursor?
    var remote: [String: SyncDevice] = [:]
}

enum DeltaError: Error {
    case resetUpload, unsupported, invalidResponse, compression
}

private func compressSyncData(_ data: Data) throws -> Data {
    var output = Data(count: Int(compressBound(uLong(data.count))))
    var size = uLongf(output.count)
    let status = output.withUnsafeMutableBytes { destination in
        data.withUnsafeBytes { source in
            compress2(destination.bindMemory(to: Bytef.self).baseAddress, &size,
                      source.bindMemory(to: Bytef.self).baseAddress, uLong(data.count), Z_DEFAULT_COMPRESSION)
        }
    }
    guard status == Z_OK else { throw DeltaError.compression }
    output.count = Int(size)
    return output
}

private struct HandoffRequest: Encodable {
    let pair: Pairing
    let upload: DeltaUpload
}

final class DeltaClient {
    private func handoff(_ upload: DeltaUpload, pairing: Pairing, root: URL) throws -> DeltaResponse {
        guard let script = Bundle.main.url(forResource: "sync_host", withExtension: "py", subdirectory: "sync") else {
            throw CocoaError(.fileNoSuchFile)
        }
        let task = Process(), input = Pipe(), output = Pipe()
        task.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        task.arguments = ["-I", "-B", script.path, root.path]
        task.standardInput = input
        task.standardOutput = output
        var data = try JSONEncoder().encode(HandoffRequest(pair: pairing, upload: upload))
        data.append(10)
        try task.run()
        defer { if task.isRunning { task.terminate() } }
        try input.fileHandleForWriting.write(contentsOf: data)
        try input.fileHandleForWriting.close()
        let result = output.fileHandleForReading.readDataToEndOfFile()
        task.waitUntilExit()
        guard task.terminationStatus == 0,
              let response = try? JSONDecoder().decode(DeltaResponse.self, from: result),
              response.version == 2, response.reset else { throw DeltaError.invalidResponse }
        return response
    }

    func send(_ message: DeltaRequest, pairing: Pairing, root: URL,
              completion: @escaping (Result<DeltaResponse, Error>) -> Void) {
        DispatchQueue.global(qos: .utility).async {
            do {
                if message.device.reset && pairing.resumeID != nil {
                    completion(.success(try self.handoff(message.device, pairing: pairing, root: root)))
                    return
                }
                var components = URLComponents()
                components.scheme = "https"; components.host = pairing.host
                components.port = pairing.port; components.path = "/sync"
                guard let url = components.url else { throw URLError(.badURL) }
                let body = try compressSyncData(JSONEncoder().encode(message))
                var request = URLRequest(url: url, timeoutInterval: 60)
                request.httpMethod = "POST"
                request.httpBody = body
                request.setValue("application/json", forHTTPHeaderField: "Content-Type")
                request.setValue("deflate", forHTTPHeaderField: "Content-Encoding")
                request.setValue("gzip", forHTTPHeaderField: "Accept-Encoding")
                request.setValue("Bearer " + pairing.token, forHTTPHeaderField: "Authorization")
                let session = URLSession(configuration: .ephemeral, delegate: PinnedSession(pairing), delegateQueue: nil)
                session.dataTask(with: request) { data, response, error in
                    defer { session.finishTasksAndInvalidate() }
                    if let error = error { completion(.failure(error)); return }
                    guard let http = response as? HTTPURLResponse else {
                        completion(.failure(DeltaError.invalidResponse)); return
                    }
                    if http.statusCode == 409 { completion(.failure(DeltaError.resetUpload)); return }
                    if [400, 415, 501].contains(http.statusCode) {
                        completion(.failure(DeltaError.unsupported)); return
                    }
                    guard http.statusCode == 200, let data = data,
                          let result = try? JSONDecoder().decode(DeltaResponse.self, from: data),
                          result.version == 2 else {
                        completion(.failure(DeltaError.invalidResponse)); return
                    }
                    completion(.success(result))
                }.resume()
            } catch { completion(.failure(error)) }
        }
    }
}

extension Tracker {
    private func deltaFile(_ pairing: Pairing) -> URL {
        root.appendingPathComponent("sync-v2-" + pairing.fingerprint.lowercased() + ".sqlite")
    }
    func loadDelta(_ pairing: Pairing) {
        let fingerprint = pairing.fingerprint.lowercased()
        guard deltaFingerprint != fingerprint else { return }
        deltaFingerprint = fingerprint
        legacySync = false
        if pairing.resumeID != nil && UserDefaults.standard.bool(forKey: "handoff-" + fingerprint) {
            // Keep the last committed DB until the new baseline commits atomically.
            deltaState = nil
            return
        }
        deltaState = try? DeltaStore(deltaFile(pairing)).load()
        if let saved = deltaState { remoteDevices = saved.remote }
    }
    func performDelta(_ pairing: Pairing, forceReset: Bool = false) {
        let generation = syncGeneration
        if forceReset && pairing.resumeID != nil && !saveVisibleHistory() {
            syncInFlight = false
            return
        }
        let previous = deltaState ?? DeltaState()
        let local = state.buckets
        let inventory = installedApps
        let name = Host.current().localizedName ?? "Mac"
        let icons = IconStore.shared.export(local, inventory: inventory)
        let identifier = deviceID
        DispatchQueue.global(qos: .utility).async { [weak self] in
        guard let self = self else { return }
        let hashes = icons.mapValues { value in
            SHA256.hash(data: Data(value.utf8)).map { String(format: "%02x", $0) }.joined()
        }
        let reset = forceReset || previous.token == nil
        let changed = reset ? local : local.filter { previous.buckets[$0.key] != $0.value }
        let deleted = reset ? [] : previous.buckets.keys.filter { local[$0] == nil }
        let changedIcons = reset ? icons : icons.filter { previous.iconHashes[$0.key] != hashes[$0.key] }
        let removedIcons = reset ? [] : previous.iconHashes.keys.filter { hashes[$0] == nil }
        let inventoryChanged = reset || previous.inventory != inventory
        let changedAnything = reset || !changed.isEmpty || !deleted.isEmpty || !changedIcons.isEmpty
            || !removedIcons.isEmpty || inventoryChanged || previous.name != name
        let token = changedAnything ? UUID().uuidString : (previous.token ?? UUID().uuidString)
        let upload = DeltaUpload(id: identifier, name: name, platform: "Mac", reset: reset,
            base: reset ? nil : previous.token, next: token, buckets: changed, deleted: deleted,
            icons: changedIcons, removedIcons: removedIcons, inventory: inventoryChanged ? inventory : nil)
        let request = DeltaRequest(version: 2, cursor: previous.cursor, device: upload)
        DeltaClient().send(request, pairing: pairing, root: self.root) { [weak self] result in
            DispatchQueue.main.async {
                guard let self = self else { return }
                guard self.syncGeneration == generation else {
                    self.syncInFlight = false
                    if self.pairing != nil { self.syncNow() }
                    return
                }
                switch result {
                case .failure(DeltaError.resetUpload) where !forceReset:
                    self.performDelta(pairing, forceReset: true)
                case .failure(DeltaError.unsupported):
                    self.legacySync = true
                    self.legacyRetryAfter = Date().addingTimeInterval(600)
                    self.syncInFlight = false
                    self.syncNow()
                case .failure(let error):
                    self.syncInFlight = false
                    self.syncStatus = "Sync failed: " + error.localizedDescription
                case .success(let response):
                    var next = DeltaState(token: token, name: name, buckets: local, iconHashes: hashes,
                                          inventory: inventory, cursor: response.cursor,
                                          remote: response.reset ? [:] : previous.remote)
                    for id in response.removedDevices { next.remote.removeValue(forKey: id) }
                    for patch in response.devices where patch.id.lowercased() != self.deviceID {
                        for (key, icon) in patch.icons { IconStore.shared.store(icon, domain: key) }
                        var device = patch.reset ? nil : next.remote[patch.id]
                        if device == nil {
                            device = SyncDevice(id: patch.id, name: patch.name, platform: patch.platform,
                                                buckets: [:], icons: nil, inventory: nil)
                        }
                        device?.name = patch.name
                        device?.platform = patch.platform
                        for key in patch.deleted { device?.buckets.removeValue(forKey: key) }
                        for (key, bucket) in patch.buckets { device?.buckets[key] = bucket }
                        if let inventory = patch.inventory { device?.inventory = inventory }
                        next.remote[patch.id] = device
                    }
                    // Commit the cursor with the corresponding data before acknowledging it.
                    if self.deltaState != nil && !changedAnything && previous.cursor == response.cursor
                        && !response.reset && response.devices.isEmpty && response.removedDevices.isEmpty {
                        self.syncInFlight = false
                        self.syncStatus = "Last synced " + Date().formatted(date: .omitted, time: .shortened)
                        return
                    }
                    let nextState = next
                    let file = self.deltaFile(pairing)
                    DeltaPersistence.queue.async {
                        let saved = Result {
                            try DeltaStore(file).commit(nextState, upload: upload, response: response)
                        }
                        DispatchQueue.main.async {
                            guard self.syncGeneration == generation else {
                                self.syncInFlight = false
                                if self.pairing != nil { self.syncNow() }
                                return
                            }
                            switch saved {
                            case .success:
                                UserDefaults.standard.removeObject(forKey: "handoff-" + pairing.fingerprint.lowercased())
                                self.deltaState = nextState
                                self.remoteDevices = nextState.remote
                                self.syncStatus = "Last synced " + Date().formatted(date: .omitted, time: .shortened)
                            case .failure(let error):
                                self.syncStatus = "Could not save sync state: " + error.localizedDescription
                            }
                            self.syncInFlight = false
                        }
                    }
                }
            }
        }
        }
    }
}
