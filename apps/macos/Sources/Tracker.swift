import AppKit
import SwiftUI
import CoreGraphics

enum TrackingMode: String, Codable, CaseIterable, Identifiable {
    case foreground = "Foreground only", background = "Background only", both = "Both", excluded = "Excluded"
    var id: String { rawValue }
    func seconds(_ foreground: Double, _ background: Double) -> Double {
        switch self {
        case .foreground: return foreground
        case .background: return background
        case .both: return foreground + background
        case .excluded: return 0
        }
    }
}

struct Bucket: Codable {
    var day: String
    var hour: Int
    var kind: String
    var id: String
    var name: String
    var system: Bool
    var foreground: Double = 0
    var background: Double = 0
}
struct InstalledApp: Codable, Identifiable {
    var id: String
    var name: String
    var system: Bool
}
struct SavedState: Codable {
    var buckets: [String: Bucket] = [:]
    var modes: [String: TrackingMode] = [:]
    var systemOverrides: [String: Bool] = [:]
    var paused = false
    var hideSystem = true
    var idleSeconds = 300.0
}
struct TabReport: Codable { var id: String; var domain: String; var selected: Bool; var icon: String? }
struct BrowserReport: Codable { var type: String; var browser: String; var paused: Bool; var tabs: [TabReport] }
struct BrowserState { var report: BrowserReport; var received: Date }
struct ActivityRow: Identifiable {
    var id: String
    var name: String
    var kind: String
    var system: Bool
    var foreground: Double
    var background: Double
    var mode: TrackingMode
    var keys: [String] = []
    var deviceID: String = "local"
    var iconKey: String { keys.first ?? id }
    var summed: Double = 0
    var total: Double { summed }
}

final class Tracker: ObservableObject {
    @Published var state = SavedState()
    @Published var installedApps: [InstalledApp] = []
    @Published var browsers: [String: BrowserState] = [:]
    @Published var currentApp = "Waiting for activity"
    @Published var idle = false
    @Published var locked = false
    @Published var setupMessage = ""
    @Published var remoteDevices: [String: SyncDevice] = [:]
    @Published var reportDevice = "all"
    @Published var mergeDevices = UserDefaults.standard.object(forKey: "mergeDevices") as? Bool ?? true {
        didSet { UserDefaults.standard.set(mergeDevices, forKey: "mergeDevices") }
    }
    @Published var syncStatus = "Not paired"
    @Published var pairing: Pairing?
    @Published var syncTransport = SyncTransport(rawValue: UserDefaults.standard.string(forKey: "syncTransport") ?? "") ?? .local
    var syncInFlight = false
    var syncGeneration = 0
    let root: URL
    private var last = Date()
    private var ticks = 0
    private var timer: Timer?
    private var observers: [NSObjectProtocol] = []
    private let dates = DateFormatter()

    init() {
        root = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("TempoLens", isDirectory: true)
        dates.locale = Locale(identifier: "en_US_POSIX")
        dates.dateFormat = "yyyy-MM-dd"
        try? FileManager.default.createDirectory(at: root.appendingPathComponent("Inbox"), withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        if let data = try? Data(contentsOf: root.appendingPathComponent("history.json")),
           let saved = try? JSONDecoder().decode(SavedState.self, from: data) { state = saved }
        installObservers()
        installHosts()
        _ = try? prepareExtensionFolder()
        let timer = Timer(timeInterval: 2, repeats: true) { [weak self] _ in self?.tick() }
        RunLoop.main.add(timer, forMode: .common)
        self.timer = timer
        drainInbox()
        refreshInstalledApps()
        initializeSync()
    }
    func refreshInstalledApps() {
        let fm = FileManager.default
        let roots = ["/Applications", "/System/Applications", "/System/Applications/Utilities",
                     "/Applications/Utilities", fm.homeDirectoryForCurrentUser.appendingPathComponent("Applications").path]
        var apps: [String: InstalledApp] = [:]
        for root in roots {
            for url in (try? fm.contentsOfDirectory(at: URL(fileURLWithPath: root), includingPropertiesForKeys: nil,
                                                    options: [.skipsHiddenFiles])) ?? [] where url.pathExtension == "app" {
                guard let bundle = Bundle(url: url), let id = bundle.bundleIdentifier, id != Bundle.main.bundleIdentifier else { continue }
                let name = (bundle.object(forInfoDictionaryKey: "CFBundleDisplayName") as? String)
                    ?? (bundle.object(forInfoDictionaryKey: "CFBundleName") as? String)
                    ?? url.deletingPathExtension().lastPathComponent
                apps[id] = InstalledApp(id: id, name: name, system: url.path.hasPrefix("/System/"))
            }
        }
        installedApps = apps.values.sorted { $0.name.localizedCaseInsensitiveCompare($1.name) == .orderedAscending }
    }

    func day(_ date: Date) -> String { dates.string(from: date) }
    func save() {
        if let data = try? JSONEncoder().encode(state) {
            try? data.write(to: root.appendingPathComponent("history.json"), options: .atomic)
        }
    }
    func update(_ change: (inout SavedState) -> Void) {
        var next = state
        change(&next)
        if next.paused != state.paused {
            // Account for the current interval using the previous pause state.
            tick()
            next.buckets = state.buckets
            last = Date()
        }
        state = next
        save()
    }
    func commonMode(_ keys: [String]) -> TrackingMode? {
        let choices = Set(keys.map { mode($0) })
        return choices.count == 1 ? choices.first : nil
    }
    func setModes(_ keys: [String], _ mode: TrackingMode) {
        update { state in for key in keys { state.modes[key] = mode } }
    }
    func setMode(_ id: String, _ mode: TrackingMode) { update { $0.modes[id] = mode } }
    func mode(_ id: String) -> TrackingMode { state.modes[id] ?? .foreground }
    func installObservers() {
        let workspace = NSWorkspace.shared.notificationCenter
        for name in [NSWorkspace.willSleepNotification, NSWorkspace.screensDidSleepNotification] {
            observers.append(workspace.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in
                self?.locked = true; self?.save(); self?.last = Date()
            })
        }
        for name in [NSWorkspace.didWakeNotification, NSWorkspace.screensDidWakeNotification] {
            observers.append(workspace.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in
                self?.locked = false; self?.last = Date()
            })
        }
        let distributed = DistributedNotificationCenter.default()
        for (name, value) in [("com.apple.screenIsLocked", true), ("com.apple.screenIsUnlocked", false)] {
            observers.append(distributed.addObserver(forName: Notification.Name(name), object: nil, queue: .main) { [weak self] _ in
                self?.locked = value; self?.last = Date(); self?.save()
            })
        }
        observers.append(NotificationCenter.default.addObserver(forName: NSApplication.willTerminateNotification, object: nil, queue: .main) { [weak self] _ in self?.save() })
    }
    func prepareExtensionFolder() throws -> URL {
        guard let resources = Bundle.main.resourceURL else {
            throw NSError(domain: "TempoLens", code: 1, userInfo: [NSLocalizedDescriptionKey: "The app resources could not be located."])
        }
        let source = resources.appendingPathComponent("extension", isDirectory: true)
        let destination = root.appendingPathComponent("Browser Extension", isDirectory: true)
        let fm = FileManager.default
        let files = try fm.contentsOfDirectory(at: source, includingPropertiesForKeys: [.isRegularFileKey])
        guard files.contains(where: { $0.lastPathComponent == "manifest.json" }) else {
            throw NSError(domain: "TempoLens", code: 2, userInfo: [NSLocalizedDescriptionKey: "The bundled extension is missing. Reinstall TempoLens."])
        }
        try fm.createDirectory(at: destination, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        for file in files where (try? file.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile) == true {
            let target = destination.appendingPathComponent(file.lastPathComponent)
            let data = try Data(contentsOf: file)
            if (try? Data(contentsOf: target)) != data {
                try data.write(to: target, options: .atomic)
            }
        }
        return destination
    }
    func installHosts() {
        guard let host = Bundle.main.url(forResource: "tempolens-host", withExtension: nil, subdirectory: "bin") else {
            setupMessage = "Run the bundled Mac app to configure browser connections."
            return
        }
        let home = FileManager.default.homeDirectoryForCurrentUser
        let paths = ["Brave": "Library/Application Support/BraveSoftware/Brave-Browser/NativeMessagingHosts",
                     "Chrome": "Library/Application Support/Google/Chrome/NativeMessagingHosts"]
        let manifest: [String: Any] = [
            "name": "com.tempolens.host", "description": "TempoLens local activity bridge",
            "path": host.path, "type": "stdio",
            "allowed_origins": ["chrome-extension://ilmlaehcdoebbjnoebdehhcbfckbhjpb/"]
        ]
        do {
            let data = try JSONSerialization.data(withJSONObject: manifest, options: [.prettyPrinted, .sortedKeys])
            for path in paths.values {
                let dir = home.appendingPathComponent(path, isDirectory: true)
                try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
                try data.write(to: dir.appendingPathComponent("com.tempolens.host.json"), options: .atomic)
            }
            setupMessage = "Local connections configured"
        } catch { setupMessage = "Could not configure connections: " + error.localizedDescription }
    }
    func drainInbox() {
        let inbox = root.appendingPathComponent("Inbox")
        let files = (try? FileManager.default.contentsOfDirectory(at: inbox, includingPropertiesForKeys: [.contentModificationDateKey])) ?? []
        for file in files where file.pathExtension == "json" {
            if let data = try? Data(contentsOf: file),
               let report = try? JSONDecoder().decode(BrowserReport.self, from: data),
               ["Brave", "Chrome"].contains(report.browser), report.type == "snapshot" {
                let received = (try? file.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate) ?? Date()
                for tab in report.tabs {
                    if let icon = tab.icon { IconStore.shared.store(icon, domain: tab.domain) }
                }
                if received >= (browsers[report.browser]?.received ?? .distantPast) {
                    browsers[report.browser] = BrowserState(report: report, received: received)
                }
            }
            try? FileManager.default.removeItem(at: file)
        }
    }
    func connected(_ name: String) -> Bool {
        guard let b = browsers[name] else { return false }
        return Date().timeIntervalSince(b.received) < 150
    }
    private func add(to buckets: inout [String: Bucket], kind: String, id: String, name: String, system: Bool, foreground: Bool, seconds: Double, date: Date) {
        let dayKey = day(date)
        let hour = Calendar.current.component(.hour, from: date)
        let key = "\(dayKey)|\(hour)|\(kind)|\(id)"
        var b = buckets[key] ?? Bucket(day: dayKey, hour: hour, kind: kind, id: id, name: name, system: system)
        if foreground { b.foreground += seconds } else { b.background += seconds }
        buckets[key] = b
    }
    func tick() {
        drainInbox()
        let now = Date()
        let elapsed = now.timeIntervalSince(last)
        let start = last
        last = now
        ticks += 1
        if ticks % 30 == 0 { refreshInstalledApps() }
        if ticks % 15 == 0 && pairing != nil { syncNow() }
        let workspace = NSWorkspace.shared
        let front = workspace.frontmostApplication
        let appName = front?.localizedName ?? "Unknown"
        if currentApp != appName { currentApp = appName }
        let eventTypes: [CGEventType] = [.mouseMoved, .keyDown, .leftMouseDown, .scrollWheel]
        let sinceInput = eventTypes.map { CGEventSource.secondsSinceLastEventType(.combinedSessionState, eventType: $0) }.min() ?? 0
        let isIdle = sinceInput >= state.idleSeconds
        if idle != isIdle { idle = isIdle }
        guard !state.paused, !locked, elapsed > 0, elapsed <= 6 else {
            if ticks % 5 == 0 { save() }
            return
        }
        let browserIDs = ["com.brave.Browser": "Brave", "com.google.Chrome": "Chrome"]
        // Split samples at hour boundaries so daily and hourly reports stay aligned.
        var buckets = state.buckets
        var cursor = start
        while cursor < now {
            let nextHour = Calendar.current.nextDate(after: cursor, matching: DateComponents(minute: 0, second: 0), matchingPolicy: .nextTime) ?? now
            let end = min(nextHour, now)
            let seconds = end.timeIntervalSince(cursor)
            if seconds <= 0 { break }
            for app in workspace.runningApplications {
                guard let id = app.bundleIdentifier, id != Bundle.main.bundleIdentifier,
                      app.activationPolicy != .prohibited else { continue }
                IconStore.shared.capture(id, running: app)
                let isFront = app.processIdentifier == front?.processIdentifier
                let browser = browserIDs[id] != nil || ["com.apple.Safari", "org.mozilla.firefox", "com.microsoft.edgemac", "company.thebrowser.Browser"].contains(id)
                let path = app.bundleURL?.path ?? ""
                let system = state.systemOverrides[id] ?? (!browser && (path.hasPrefix("/System/") || id == "com.apple.finder"))
                if isFront && idle { continue }
                add(to: &buckets, kind: "app", id: id, name: app.localizedName ?? id, system: system, foreground: isFront, seconds: seconds, date: cursor)
            }
            let runningIDs = Set(workspace.runningApplications.compactMap { $0.bundleIdentifier })
            let frontBrowser = front?.bundleIdentifier.flatMap { browserIDs[$0] }
            var sites: [String: Bool] = [:]
            for (name, b) in browsers where connected(name) && !b.report.paused {
                let bundleID = browserIDs.first(where: { $0.value == name })?.key ?? ""
                guard runningIDs.contains(bundleID) else { continue }
                for tab in b.report.tabs {
                    // Count each domain once per interval, even with duplicate tabs.
                    sites[tab.domain] = (sites[tab.domain] ?? false) || (frontBrowser == name && tab.selected)
                }
            }
            for (domain, isFront) in sites {
                if isFront && idle { continue }
                add(to: &buckets, kind: "site", id: domain, name: domain, system: false, foreground: isFront, seconds: seconds, date: cursor)
            }
            cursor = end
        }
        // Publish one snapshot per sample so controls retain their identity.
        state.buckets = buckets
        if ticks % 5 == 0 { save() }
    }
    func rows(for day: String?, includeHidden: Bool = false, includeRemote: Bool = false) -> [ActivityRow] {
        let all = includeRemote && reportDevice == "all" && !remoteDevices.isEmpty
        var sources: [(String, String, [Bucket])] = []
        if !includeRemote || reportDevice == "local" || reportDevice == "all" {
            sources.append(("local", "Mac", Array(state.buckets.values)))
        }
        if includeRemote {
            for d in remoteDevices.values where reportDevice == "all" || reportDevice == d.id {
                sources.append((d.id, d.platform, Array(d.buckets.values)))
            }
        }
        if day == nil && includeHidden {
            let inventories: [String: [InstalledApp]] = ["local": installedApps].merging(
                remoteDevices.mapValues { $0.inventory ?? [] }, uniquingKeysWith: { a, _ in a })
            for index in sources.indices {
                let device = sources[index].0
                for app in inventories[device] ?? [] {
                    sources[index].2.append(Bucket(day: "", hour: 0, kind: "app", id: app.id,
                                                    name: app.name, system: app.system))
                }
            }
        }
        let aliases = ["brave browser":"brave", "brave web browser":"brave", "google chrome":"chrome",
                       "firefox web browser":"firefox", "visual studio code":"vscode",
                       "chatgpt desktop":"chatgpt"]
        var result: [String: ActivityRow] = [:]
        var owners: [String: [String: String]] = [:]
        for (device, _, buckets) in sources {
            for b in buckets where day == nil || b.day == day {
                let key = b.kind + ":" + b.id
                let system = state.systemOverrides[b.id] ?? b.system
                let timing = mode(key)
                if (system && state.hideSystem) || (!includeHidden && timing == .excluded) { continue }
                let name = b.name.lowercased().split(whereSeparator: { $0.isWhitespace }).joined(separator: " ")
                var match = aliases[name] ?? name
                if b.kind == "site" {
                    match = b.id.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: "."))
                    if match.hasPrefix("www.") { match = String(match.dropFirst(4)) }
                }
                var group = device + "|" + key
                if all && mergeDevices {
                    let shared = b.kind + "|" + match
                    if owners[shared]?[device] == nil || owners[shared]?[device] == key {
                        owners[shared, default: [:]][device] = key
                        group = shared
                    }
                }
                if result[group] == nil {
                    let title = b.name
                    result[group] = ActivityRow(id: group, name: title, kind: b.kind,
                        system: system, foreground: 0, background: 0, mode: timing, keys: [key], deviceID: device)
                }
                if result[group]?.keys.contains(key) == false { result[group]?.keys.append(key) }
                result[group]?.foreground += b.foreground
                result[group]?.background += b.background
                result[group]?.summed += timing.seconds(b.foreground, b.background)
            }
        }
        return result.values.sorted { $0.total == $1.total ? $0.name < $1.name : $0.total > $1.total }
    }
    func foregroundTotal(_ day: String) -> Double {
        reportBuckets.filter { $0.day == day && $0.kind == "app" && !(state.systemOverrides[$0.id] ?? $0.system) }.reduce(0) { $0 + $1.foreground }
    }
    func hourly(_ day: String) -> [Double] {
        var hours = Array(repeating: 0.0, count: 24)
        for b in reportBuckets where b.day == day && b.kind == "app" && !(state.systemOverrides[b.id] ?? b.system) {
            hours[b.hour] += b.foreground
        }
        return hours
    }
    func clearHistory() { update { $0.buckets = [:] } }
}
