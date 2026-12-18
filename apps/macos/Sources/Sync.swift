import Foundation
import AppKit
import CryptoKit
import Security

struct SyncDevice: Codable, Identifiable {
    var id: String
    var name: String
    var platform: String
    var buckets: [String: Bucket]
    var icons: [String: String]? = nil
    var inventory: [InstalledApp]? = nil
}
struct Pairing: Codable {
    var host: String
    var port: Int
    var fingerprint: String
    var token: String
    static func parse(_ code: String) -> Pairing? {
        guard code.trimmingCharacters(in: .whitespacesAndNewlines).hasPrefix("tl1.") else { return nil }
        var b64 = String(code.trimmingCharacters(in: .whitespacesAndNewlines).dropFirst(4))
            .replacingOccurrences(of: "-", with: "+").replacingOccurrences(of: "_", with: "/")
        b64 += String(repeating: "=", count: (4 - b64.count % 4) % 4)
        guard let data = Data(base64Encoded: b64), let p = try? JSONDecoder().decode(Pairing.self, from: data),
              !p.host.isEmpty, p.host.allSatisfy({ $0.isLetter || $0.isNumber || $0 == "." || $0 == "-" }),
              (1...65535).contains(p.port), p.fingerprint.count == 64,
              p.fingerprint.allSatisfy({ $0.isHexDigit }), p.token.count >= 32 else { return nil }
        return p
    }
}

enum PairingKeychain {
    static let query: [String: Any] = [kSecClass as String: kSecClassGenericPassword,
        kSecAttrService as String: "com.tempolens.sync", kSecAttrAccount as String: "pairing"]
    static func load() -> Pairing? {
        var q = query
        q[kSecReturnData as String] = true
        q[kSecMatchLimit as String] = kSecMatchLimitOne
        var result: CFTypeRef?
        guard SecItemCopyMatching(q as CFDictionary, &result) == errSecSuccess, let data = result as? Data else { return nil }
        return try? JSONDecoder().decode(Pairing.self, from: data)
    }
    static func save(_ pairing: Pairing) -> Bool {
        guard let data = try? JSONEncoder().encode(pairing) else { return false }
        let update = [kSecValueData as String: data]
        let status = SecItemUpdate(query as CFDictionary, update as CFDictionary)
        if status == errSecSuccess { return true }
        var q = query
        q[kSecValueData as String] = data
        return SecItemAdd(q as CFDictionary, nil) == errSecSuccess
    }
    static func delete() { SecItemDelete(query as CFDictionary) }
}

final class PinnedSession: NSObject, URLSessionDelegate {
    let pairing: Pairing
    init(_ pairing: Pairing) { self.pairing = pairing }
    func urlSession(_ session: URLSession, didReceive challenge: URLAuthenticationChallenge,
                    completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        guard challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust,
              challenge.protectionSpace.host.lowercased() == pairing.host.lowercased(),
              let trust = challenge.protectionSpace.serverTrust,
              let chain = SecTrustCopyCertificateChain(trust) as? [SecCertificate], let leaf = chain.first else {
            completionHandler(.cancelAuthenticationChallenge, nil); return
        }
        let fingerprint = SHA256.hash(data: SecCertificateCopyData(leaf) as Data)
            .map { String(format: "%02x", $0) }.joined()
        guard fingerprint == pairing.fingerprint.lowercased() else {
            completionHandler(.cancelAuthenticationChallenge, nil); return
        }
        completionHandler(.useCredential, URLCredential(trust: trust))
    }
    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

final class SyncClient {
    func send(_ device: SyncDevice, pairing: Pairing, completion: @escaping (Result<[SyncDevice], Error>) -> Void) {
        var components = URLComponents()
        components.scheme = "https"; components.host = pairing.host; components.port = pairing.port; components.path = "/sync"
        guard let url = components.url, let body = try? JSONEncoder().encode(["device": device]) else {
            completion(.failure(URLError(.badURL))); return
        }
        var request = URLRequest(url: url, timeoutInterval: 25)
        request.httpMethod = "POST"
        request.httpBody = body
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.setValue("Bearer " + pairing.token, forHTTPHeaderField: "Authorization")
        let session = URLSession(configuration: .ephemeral, delegate: PinnedSession(pairing), delegateQueue: nil)
        session.dataTask(with: request) { data, response, error in
            defer { session.finishTasksAndInvalidate() }
            if let error = error { completion(.failure(error)); return }
            guard let http = response as? HTTPURLResponse, http.statusCode == 200, let data = data,
                  let result = try? JSONDecoder().decode([String: [SyncDevice]].self, from: data),
                  let devices = result["devices"] else {
                completion(.failure(URLError(.badServerResponse))); return
            }
            completion(.success(devices))
        }.resume()
    }
}

extension Tracker {
    func pair(_ code: String) {
        guard let pairing = Pairing.parse(code) else { syncStatus = "Invalid pairing code."; return }
        guard PairingKeychain.save(pairing) else { syncStatus = "Could not save pairing to Keychain."; return }
        self.pairing = pairing
        reportDevice = "all"
        syncGeneration += 1
        syncNow()
    }
    func unpair() {
        PairingKeychain.delete()
        pairing = nil
        syncGeneration += 1
        remoteDevices = [:]
        reportDevice = "local"
        syncStatus = "Not paired"
        try? FileManager.default.removeItem(at: root.appendingPathComponent("remote.json"))
    }
    func syncNow() {
        guard let pairing = pairing, !syncInFlight else { return }
        syncInFlight = true
        syncStatus = "Syncing…"
        let generation = syncGeneration
        var iconBuckets = state.buckets
        for app in installedApps {
            iconBuckets["inventory|" + app.id] = Bucket(day: "", hour: 0, kind: "app", id: app.id,
                                                        name: app.name, system: app.system)
        }
        let device = SyncDevice(id: deviceID, name: Host.current().localizedName ?? "Mac",
                                platform: "Mac", buckets: state.buckets, icons: IconStore.shared.export(iconBuckets),
                                inventory: installedApps)
        SyncClient().send(device, pairing: pairing) { [weak self] result in
            DispatchQueue.main.async {
                guard let self = self else { return }
                self.syncInFlight = false
                guard self.syncGeneration == generation else { return }
                switch result {
                case .success(let devices):
                    for device in devices {
                        for (domain, icon) in device.icons ?? [:] { IconStore.shared.store(icon, domain: domain) }
                    }
                    self.remoteDevices = Dictionary(devices.filter { $0.id.lowercased() != self.deviceID }.map {
                        var clean = $0
                        clean.icons = nil
                        return (clean.id, clean)
                    },
                                                    uniquingKeysWith: { _, new in new })
                    if let data = try? JSONEncoder().encode(self.remoteDevices) {
                        try? data.write(to: self.root.appendingPathComponent("remote.json"), options: .atomic)
                    }
                    self.syncStatus = "Last synced " + Date().formatted(date: .omitted, time: .shortened)
                case .failure(let error):
                    self.syncStatus = "Sync failed: " + error.localizedDescription
                }
            }
        }
    }
    func initializeSync() {
        if let data = try? Data(contentsOf: root.appendingPathComponent("remote.json")),
           let devices = try? JSONDecoder().decode([String: SyncDevice].self, from: data) { remoteDevices = devices }
        pairing = PairingKeychain.load()
        syncStatus = pairing == nil ? "Not paired" : "Waiting to sync"
        if pairing == nil { reportDevice = "local" }
        if pairing != nil { syncNow() }
    }
    var deviceID: String {
        if let id = UserDefaults.standard.string(forKey: "syncDeviceID") { return id }
        let id = UUID().uuidString.lowercased()
        UserDefaults.standard.set(id, forKey: "syncDeviceID")
        return id
    }
    var reportBuckets: [Bucket] {
        let local = Array(state.buckets.values)
        if reportDevice == "local" { return local }
        if reportDevice == "all" { return local + remoteDevices.values.flatMap { $0.buckets.values } }
        return remoteDevices[reportDevice].map { Array($0.buckets.values) } ?? []
    }
}
