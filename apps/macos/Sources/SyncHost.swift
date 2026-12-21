import Foundation
import AppKit

private struct HostEvent: Decodable {
    var code: String?
    var address: String?
    var request: String?
    var devices: [SyncDevice]?
    var completed: Double?
    var error: String?
}

private struct SnapshotReply: Encodable {
    let request: String
    let device: SyncDevice
}

/// Keep only one listener. EOF on the input pipe also stops it when the app exits.
final class SyncHost {
    private let process = Process()
    private let input = Pipe()
    private let output = Pipe()
    private let writer = DispatchQueue(label: "TempoLens.sync.host.input")

    func start(root: URL, configuration: [String: String], receive: @escaping (Data?) -> Void) throws {
        guard let script = Bundle.main.url(forResource: "sync_host", withExtension: "py", subdirectory: "sync") else {
            throw CocoaError(.fileNoSuchFile)
        }
        process.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        process.arguments = ["-I", "-B", script.path, root.path]
        process.standardInput = input
        process.standardOutput = output
        try process.run()
        send(configuration)
        let stream = output.fileHandleForReading
        DispatchQueue.global(qos: .utility).async {
            var pending = Data()
            while true {
                let part = stream.availableData
                if part.isEmpty { break }
                pending.append(part)
                while let split = pending.firstIndex(of: 10) {
                    let line = Data(pending[..<split])
                    pending.removeSubrange(...split)
                    DispatchQueue.main.async { receive(line) }
                }
            }
            DispatchQueue.main.async { receive(nil) }
        }
    }

    func send<T: Encodable>(_ value: T) {
        let pipe = input.fileHandleForWriting
        writer.async {
            guard var data = try? JSONEncoder().encode(value) else { return }
            data.append(10)
            try? pipe.write(contentsOf: data)
        }
    }

    func stop() {
        if process.isRunning { process.terminate() }
        try? input.fileHandleForWriting.close()
    }
}

extension Tracker {
    func startHosting(address: String, peer: String) {
        guard pairing == nil, syncHost == nil, !syncInFlight else { return }
        let host = SyncHost()
        syncHost = host
        syncStatus = "Starting sync server…"
        let config = ["deviceID": deviceID, "transport": syncTransport.rawValue, "address": address, "peer": peer]
        do {
            try host.start(root: root, configuration: config) { [weak self, weak host] data in
                guard let self = self, let host = host, self.syncHost === host else { return }
                guard let data = data, let event = try? JSONDecoder().decode(HostEvent.self, from: data) else {
                    self.stopHosting()
                    self.syncStatus = "Server stopped. Check Python 3 and the network settings."
                    return
                }
                if let error = event.error {
                    self.stopHosting()
                    self.syncStatus = error
                } else if let code = event.code, let ip = event.address {
                    self.hostCode = code
                    self.syncStatus = "Hosting on " + ip
                    UserDefaults.standard.set(config, forKey: "syncHostConfig")
                } else if let ticket = event.request {
                    let device = SyncDevice(id: self.deviceID, name: Host.current().localizedName ?? "Mac",
                        platform: "Mac", buckets: self.state.buckets,
                        icons: IconStore.shared.export(self.state.buckets, inventory: self.installedApps),
                        inventory: self.installedApps)
                    host.send(SnapshotReply(request: ticket, device: device))
                } else if let devices = event.devices {
                    let firstSync = self.remoteDevices.isEmpty
                    self.remoteDevices = Dictionary(uniqueKeysWithValues: devices.filter { $0.id != self.deviceID }.map { ($0.id, $0) })
                    if firstSync && !self.remoteDevices.isEmpty { self.reportDevice = "all" }
                    if let completed = event.completed {
                        self.syncStatus = "Last synced " + Date(timeIntervalSince1970: completed).formatted(date: .omitted, time: .shortened)
                    }
                }
            }
        } catch {
            stopHosting()
            syncStatus = "Couldn’t start the server. Check Xcode Command Line Tools."
        }
    }

    func stopHosting() {
        guard saveVisibleHistory() else { return }
        syncHost?.stop()
        syncHost = nil
        hostCode = ""
        UserDefaults.standard.removeObject(forKey: "syncHostConfig")
        syncStatus = "Server stopped"
    }
}
