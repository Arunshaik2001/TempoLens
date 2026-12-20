import AppKit
import SwiftUI
import CoreGraphics
import IOKit.ps
import Darwin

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

struct ActivitySpan: Codable, Equatable {
    var start: Double
    var end: Double
    var foreground: Bool
}

struct BrowserTime: Codable, Equatable {
    var foreground = 0.0
    var background = 0.0
}
struct Bucket: Codable, Equatable {
    var day: String
    var hour: Int
    var kind: String
    var id: String
    var name: String
    var system: Bool
    var foreground: Double = 0
    var background: Double = 0
    var spans: [ActivitySpan]? = nil
    var browserTimes: [String: BrowserTime]?
    var sourceBrowser: String?

    func projected(merge: Bool) -> [Bucket] {
        guard kind == "site", !merge else { return [self] }
        let sources = browserTimes ?? ["Unknown browser": BrowserTime(foreground: foreground, background: background)]
        return sources.map { browser, times in
            var row = self
            row.sourceBrowser = browser
            row.name = id + " · " + browser
            row.foreground = times.foreground
            row.background = times.background
            return row
        }
    }
}
struct InstalledApp: Codable, Identifiable, Equatable {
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
struct BrowserReport: Codable { var type: String; var browser: String; var paused: Bool; var tabs: [TabReport]; var profile: String? }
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

struct TrackedApp {
    let id: String
    let name: String
    let system: Bool
    let foreground: Bool
}

// Several running processes can share a bundle ID. Store one observation per
// app so a single interval is charged at most once, even with helper instances.
func uniqueTrackedApps(_ observations: [TrackedApp]) -> [TrackedApp] {
    Dictionary(grouping: observations, by: \.id).values.compactMap { instances in
        instances.first(where: \.foreground) ?? instances.first
    }
}

private struct TrackedSite {
    var until: Date
    var foregroundUntil: Date?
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
    @Published var mergeBrowsers = UserDefaults.standard.object(forKey: "mergeBrowsers") as? Bool ?? true {
        didSet { UserDefaults.standard.set(mergeBrowsers, forKey: "mergeBrowsers") }
    }
    @Published var mergeDevices = UserDefaults.standard.object(forKey: "mergeDevices") as? Bool ?? true {
        didSet { UserDefaults.standard.set(mergeDevices, forKey: "mergeDevices") }
    }
    @Published var syncStatus = "Not paired"
    @Published var pairing: Pairing?
    @Published var syncTransport = SyncTransport(rawValue: UserDefaults.standard.string(forKey: "syncTransport") ?? "") ?? .local
    var syncInFlight = false
    var syncGeneration = 0
    var deltaState: DeltaState?
    var deltaFingerprint: String?
    var legacySync = false
    var legacyRetryAfter = Date.distantPast
    let root: URL
    private var last = Date()
    @Published private(set) var onBattery = false
    private var timer: Timer?
    private var inboxWatchers: [DispatchSourceFileSystemObject] = []
    private var inboxes: [URL] = []
    private var inboxWork: DispatchWorkItem?
    private var observers: [NSObjectProtocol] = []
    private var apps: [TrackedApp] = []
    private var sites: [String: [String: TrackedSite]] = [:]
    private var lastInput = Date()
    private var lastSave = Date()
    private var lastSync = Date()
    private var lastInventory = Date()
    private var lastReconcile = Date()
    private var suspensionReasons = Set<String>()
    private var dirty = false
    private let writer = DispatchQueue(label: "com.tempolens.history-writer", qos: .utility)
    private let dates = DateFormatter()

    init() {
        root = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("TempoLens", isDirectory: true)
        dates.locale = Locale(identifier: "en_US_POSIX")
        dates.dateFormat = "yyyy-MM-dd"
        try? FileManager.default.createDirectory(at: root.appendingPathComponent("Inbox"), withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        if let data = try? Data(contentsOf: root.appendingPathComponent("history.json")),
           let saved = try? JSONDecoder().decode(SavedState.self, from: data) { state = saved }
        inboxes = [root.appendingPathComponent("Inbox")]
        if let group = Bundle.main.object(forInfoDictionaryKey: "TempoLensGroup") as? String,
           let container = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: group) {
            let safari = container.appendingPathComponent("SafariInbox", isDirectory: true)
            try? FileManager.default.createDirectory(at: safari, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
            inboxes.append(safari)
        }
        installObservers()
        installHosts()
        _ = try? prepareExtensionFolder()
        lastInput = inputDate(at: last)
        onBattery = Self.usingBattery()
        drainInbox()
        refreshSnapshot()
        refreshInstalledApps()
        for inbox in inboxes { installInboxWatcher(inbox) }
        scheduleTimer()
        initializeSync()
        checkWeeklyNotification()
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
        let inventory = apps.values.sorted { $0.name.localizedCaseInsensitiveCompare($1.name) == .orderedAscending }
        if inventory != installedApps { installedApps = inventory }
    }

    func day(_ date: Date) -> String { dates.string(from: date) }
    // Encode and write off the main thread. The serial queue preserves save order.
    func save(wait: Bool = false) {
        let snapshot = state
        let file = root.appendingPathComponent("history.json")
        let write = {
            if let data = try? JSONEncoder().encode(snapshot) {
                try? data.write(to: file, options: .atomic)
            }
        }
        if wait { writer.sync(execute: write) } else { writer.async(execute: write) }
        dirty = false
        lastSave = Date()
    }
    func update(_ change: (inout SavedState) -> Void) {
        var next = state
        change(&next)
        // Attribute elapsed time using the previous settings before applying changes.
        checkpoint(at: Date())
        next.buckets = state.buckets
        state = next
        refreshSnapshot()
        save()
    }
    func markSyncAttempt() { lastSync = Date() }
    func commonMode(_ keys: [String]) -> TrackingMode? {
        let choices = Set(keys.map { mode($0) })
        return choices.count == 1 ? choices.first : nil
    }
    func setModes(_ keys: [String], _ mode: TrackingMode) {
        update { state in for key in keys { state.modes[key] = mode } }
    }
    func setMode(_ id: String, _ mode: TrackingMode) { update { $0.modes[id] = mode } }
    func mode(_ id: String) -> TrackingMode { state.modes[id] ?? .foreground }
    private static func usingBattery() -> Bool {
        guard let info = IOPSCopyPowerSourcesInfo()?.takeRetainedValue(),
              let source = IOPSGetProvidingPowerSourceType(info)?.takeUnretainedValue() else { return false }
        return source as String == kIOPSBatteryPowerValue
    }
    private func scheduleTimer() {
        timer?.invalidate()
        guard !locked else { return }
        let interval: TimeInterval = onBattery ? 15 : 5
        let timer = Timer(timeInterval: interval, repeats: true) { [weak self] _ in self?.tick() }
        timer.tolerance = interval * 0.2
        RunLoop.main.add(timer, forMode: .common)
        self.timer = timer
    }
    private func installInboxWatcher(_ inbox: URL) {
        let fd = open(inbox.path, O_EVTONLY)
        guard fd >= 0 else { return } // Periodic reconciliation remains available.
        let source = DispatchSource.makeFileSystemObjectSource(fileDescriptor: fd, eventMask: [.write, .rename, .delete], queue: .main)
        source.setEventHandler { [weak self] in
            guard let self = self else { return }
            self.inboxWork?.cancel()
            let work = DispatchWorkItem { [weak self] in
                guard let self = self else { return }
                if self.inboxes.contains(where: { dir in
                    (try? FileManager.default.contentsOfDirectory(atPath: dir.path))?.contains(where: { $0.hasSuffix(".json") }) == true
                }) { self.environmentChanged() }
            }
            self.inboxWork = work
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.25, execute: work)
        }
        source.setCancelHandler { close(fd) }
        inboxWatchers.append(source)
        source.resume()
    }
    private func environmentChanged() {
        checkpoint(at: Date())
        drainInbox()
        refreshSnapshot()
    }
    private func suspendTracking(_ reason: String) {
        suspensionReasons.insert(reason)
        guard !locked else { return }
        checkpoint(at: Date())
        locked = true
        timer?.invalidate()
        save(wait: true)
    }
    private func resumeTracking(_ reason: String) {
        suspensionReasons.remove(reason)
        guard locked, suspensionReasons.isEmpty else { return }
        locked = false
        last = Date()
        lastInput = inputDate(at: last)
        onBattery = Self.usingBattery()
        drainInbox()
        refreshSnapshot()
        scheduleTimer()
        if pairing != nil { syncNow() }
    }
    func installObservers() {
        let workspace = NSWorkspace.shared.notificationCenter
        for name in [NSWorkspace.didActivateApplicationNotification, NSWorkspace.didLaunchApplicationNotification,
                     NSWorkspace.didTerminateApplicationNotification] {
            observers.append(workspace.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in
                self?.environmentChanged()
            })
        }
        for (name, reason) in [(NSWorkspace.willSleepNotification, "system"), (NSWorkspace.screensDidSleepNotification, "screen")] {
            observers.append(workspace.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in
                self?.suspendTracking(reason)
            })
        }
        for (name, reason) in [(NSWorkspace.didWakeNotification, "system"), (NSWorkspace.screensDidWakeNotification, "screen")] {
            observers.append(workspace.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in
                self?.resumeTracking(reason)
            })
        }
        let distributed = DistributedNotificationCenter.default()
        observers.append(distributed.addObserver(forName: Notification.Name("com.apple.screenIsLocked"), object: nil, queue: .main) { [weak self] _ in
            self?.suspendTracking("session")
        })
        observers.append(distributed.addObserver(forName: Notification.Name("com.apple.screenIsUnlocked"), object: nil, queue: .main) { [weak self] _ in
            self?.resumeTracking("session")
        })
        observers.append(NotificationCenter.default.addObserver(forName: NSApplication.willTerminateNotification, object: nil, queue: .main) { [weak self] _ in
            guard let self = self else { return }
            self.checkpoint(at: Date())
            self.save(wait: true)
        })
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
        let paths = ["Firefox": "Library/Application Support/Mozilla/NativeMessagingHosts",
                     "Brave": "Library/Application Support/BraveSoftware/Brave-Browser/NativeMessagingHosts",
                     "Chrome": "Library/Application Support/Google/Chrome/NativeMessagingHosts"]
        var extensionIDs = ["ilmlaehcdoebbjnoebdehhcbfckbhjpb"]
        if let config = Bundle.main.url(forResource: "store-extension-id", withExtension: "txt"),
           let raw = try? String(contentsOf: config, encoding: .utf8) {
            let storeID = raw.trimmingCharacters(in: .whitespacesAndNewlines)
            if !storeID.isEmpty {
                guard storeID.range(of: "^[a-p]{32}$", options: .regularExpression) != nil else {
                    setupMessage = "Invalid Chrome Web Store extension ID in the app bundle."
                    return
                }
                if !extensionIDs.contains(storeID) { extensionIDs.append(storeID) }
            }
        }
        let manifest: [String: Any] = [
            "name": "com.tempolens.host", "description": "TempoLens local activity bridge",
            "path": host.path, "type": "stdio",
            "allowed_origins": extensionIDs.map { "chrome-extension://\($0)/" }
        ]
        do {

            var configured = false
            for (name, path) in paths {
                let id = name == "Firefox" ? "org.mozilla.firefox" : name == "Brave" ? "com.brave.Browser" : "com.google.Chrome"
                guard NSWorkspace.shared.urlForApplication(withBundleIdentifier: id) != nil else { continue }
                var registration = manifest
                if name == "Firefox" {
                    registration.removeValue(forKey: "allowed_origins")
                    registration["allowed_extensions"] = ["tempolens@tempolens.local"]
                }
                let data = try JSONSerialization.data(withJSONObject: registration, options: [.prettyPrinted, .sortedKeys])
                configured = true
                let dir = home.appendingPathComponent(path, isDirectory: true)
                try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
                try data.write(to: dir.appendingPathComponent("com.tempolens.host.json"), options: .atomic)
            }
            setupMessage = configured ? "Local connections configured" : "Install Brave, Chrome or Firefox to use native messaging."
        } catch { setupMessage = "Could not configure connections: " + error.localizedDescription }
    }
    func drainInbox() {
        for inbox in inboxes { drainInbox(inbox) }
    }
    private func drainInbox(_ inbox: URL) {
        let files = (try? FileManager.default.contentsOfDirectory(at: inbox, includingPropertiesForKeys: [.contentModificationDateKey])) ?? []
        for file in files where file.pathExtension == "json" {
            if let data = try? Data(contentsOf: file),
               let report = try? JSONDecoder().decode(BrowserReport.self, from: data),
               ["Brave", "Chrome", "Firefox", "Safari"].contains(report.browser), report.type == "snapshot" {
                let received = (try? file.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate) ?? Date()
                for tab in report.tabs {
                    if let icon = tab.icon { IconStore.shared.store(icon, domain: tab.domain) }
                }
                let source = report.browser + "|" + (report.profile ?? "legacy")
                if received >= (browsers[source]?.received ?? .distantPast) {
                    browsers[source] = BrowserState(report: report, received: received)
                }
            }
            try? FileManager.default.removeItem(at: file)
        }
    }
    func profileCount(_ name: String) -> Int {
        browsers.values.filter { $0.report.browser == name && Date().timeIntervalSince($0.received) < 300 }.count
    }
    func connected(_ name: String) -> Bool { profileCount(name) > 0 }
    func browserStatus(_ name: String) -> String {
        let count = profileCount(name)
        if count == 0 { return "Not connected" }
        return count == 1 ? "Connected" : "Connected · " + String(count) + " profiles"
    }
    private func inputDate(at now: Date) -> Date {
        let types: [CGEventType] = [.mouseMoved, .keyDown, .leftMouseDown, .scrollWheel]
        let seconds = types.map { CGEventSource.secondsSinceLastEventType(.combinedSessionState, eventType: $0) }
            .filter { $0.isFinite && $0 >= 0 }.min() ?? 0
        return now.addingTimeInterval(-min(seconds, 604800))
    }
    private func refreshSnapshot() {
        let workspace = NSWorkspace.shared
        let front = workspace.frontmostApplication
        let name = front?.localizedName ?? "Unknown"
        if currentApp != name { currentApp = name }
        let running = workspace.runningApplications
        let browserIDs = ["com.brave.Browser": "Brave", "com.google.Chrome": "Chrome", "org.mozilla.firefox": "Firefox", "com.apple.Safari": "Safari"]
        let observations: [TrackedApp] = running.compactMap { app in
            guard let id = app.bundleIdentifier, id != Bundle.main.bundleIdentifier,
                  app.activationPolicy != .prohibited else { return nil }
            let browser = browserIDs[id] != nil || ["com.apple.Safari", "org.mozilla.firefox", "com.microsoft.edgemac", "company.thebrowser.Browser"].contains(id)
            let system = state.systemOverrides[id] ?? (!browser && ((app.bundleURL?.path ?? "").hasPrefix("/System/") || id == "com.apple.finder"))
            return TrackedApp(id: id, name: app.localizedName ?? id, system: system,
                              foreground: app.processIdentifier == front?.processIdentifier)
        }
        apps = uniqueTrackedApps(observations)
        let ids = Set(running.compactMap { $0.bundleIdentifier })
        let frontBrowser = front?.bundleIdentifier.flatMap { browserIDs[$0] }
        var result: [String: [String: TrackedSite]] = [:]
        let now = Date()
        if browsers.values.contains(where: { now.timeIntervalSince($0.received) >= 300 }) {
            browsers = browsers.filter { now.timeIntervalSince($0.value.received) < 300 }
        }
        for (bundle, browser) in browserIDs where ids.contains(bundle) {
            let profiles = browsers.filter { $0.value.report.browser == browser }
            let owner = profiles.filter { $0.value.report.tabs.contains(where: \.selected) }
                .max { $0.value.received < $1.value.received }?.key
            for (key, state) in profiles where !state.report.paused {
                let until = state.received.addingTimeInterval(300)
                for tab in state.report.tabs {
                    let foreground = frontBrowser == browser && key == owner && tab.selected
                    var site = result[tab.domain]?[browser] ?? TrackedSite(until: until, foregroundUntil: nil)
                    site.until = max(site.until, until)
                    if foreground { site.foregroundUntil = until }
                    result[tab.domain, default: [:]][browser] = site
                }
            }
        }
        sites = result
    }
    private func checkpoint(at now: Date) {
        let start = last
        let latest = inputDate(at: now)
        let previousInput = lastInput
        last = now
        lastInput = max(previousInput, latest)
        let isIdle = now.timeIntervalSince(lastInput) >= state.idleSeconds
        if idle != isIdle { idle = isIdle }
        guard !state.paused, !locked, now > start, now.timeIntervalSince(start) <= 120 else { return }
        // Split at idle and browser expiry boundaries as well as hour boundaries.
        var boundaries = [start, now]
        for date in [previousInput.addingTimeInterval(state.idleSeconds), latest,
                     latest.addingTimeInterval(state.idleSeconds)] + sites.values.flatMap({ $0.values }).flatMap({ [$0.until, $0.foregroundUntil].compactMap { $0 } }) {
            if date > start && date < now { boundaries.append(date) }
        }
        boundaries = Array(Set(boundaries)).sorted()
        var buckets = state.buckets
        var changed = false
        for index in 0..<(boundaries.count - 1) {
            var cursor = boundaries[index]
            let limit = boundaries[index + 1]
            while cursor < limit {
                let hourEnd = Calendar.current.dateInterval(of: .hour, for: cursor)?.end ?? limit
                let end = min(limit, hourEnd)
                let seconds = end.timeIntervalSince(cursor)
                guard seconds > 0 else { break }
                let midpoint = cursor.addingTimeInterval(seconds / 2)
                let input = midpoint >= latest ? latest : previousInput
                let active = midpoint.timeIntervalSince(input) < state.idleSeconds
                let dayKey = day(cursor)
                let hour = Calendar.current.component(.hour, from: cursor)
                func add(_ kind: String, _ id: String, _ name: String, _ system: Bool, _ foreground: Bool, sources: [String: Bool] = [:]) {
                    let key = "\(dayKey)|\(hour)|\(kind)|\(id)" + (sources.isEmpty ? "" : "|browsers")
                    var bucket = buckets[key] ?? Bucket(day: dayKey, hour: hour, kind: kind, id: id, name: name, system: system)
                    if foreground { bucket.foreground += seconds } else { bucket.background += seconds }
                    if kind == "app" || kind == "site" {
                        let span = ActivitySpan(start: cursor.timeIntervalSince1970, end: end.timeIntervalSince1970, foreground: foreground)
                        var spans = bucket.spans ?? []
                        if let previous = spans.last, previous.foreground == foreground, abs(previous.end - span.start) < 0.001 {
                            spans[spans.count - 1].end = span.end
                        } else {
                            spans.append(span)
                        }
                        bucket.spans = spans
                    }
                    for (browser, front) in sources {
                        var times = bucket.browserTimes?[browser] ?? BrowserTime()
                        if front { times.foreground += seconds } else { times.background += seconds }
                        if bucket.browserTimes == nil { bucket.browserTimes = [:] }
                        bucket.browserTimes?[browser] = times
                    }
                    buckets[key] = bucket
                    changed = true
                }
                for app in apps where !app.foreground || active {
                    add("app", app.id, app.name, app.system, app.foreground)
                }
                for (domain, profiles) in sites {
                    var sources: [String: Bool] = [:]
                    for (browser, site) in profiles where midpoint < site.until {
                        let front = site.foregroundUntil.map { midpoint < $0 } ?? false
                        if !front || active { sources[browser] = front }
                    }
                    if !sources.isEmpty { add("site", domain, domain, false, sources.values.contains(true), sources: sources) }
                }
                cursor = end
            }
        }
        if changed {
            state.buckets = buckets
            dirty = true
        }
    }
    private var lastWeeklyCheck = Date.distantPast
    func tick() {
        let now = Date()
        if now.timeIntervalSince(lastWeeklyCheck) >= 60 {
            lastWeeklyCheck = now
            checkWeeklyNotification()
        }
        checkpoint(at: now)
        drainInbox()
        if now.timeIntervalSince(lastReconcile) >= 60 {
            refreshSnapshot()
            lastReconcile = now
        } else {
            // Inbox events are normally handled by the watcher; reconcile if it is unavailable.
            if inboxWatchers.count < inboxes.count { refreshSnapshot() }
        }
        if now.timeIntervalSince(lastInventory) >= 300 {
            refreshInstalledApps()
            lastInventory = now
        }
        if dirty && now.timeIntervalSince(lastSave) >= (onBattery ? 60 : 30) { save() }
        let power = Self.usingBattery()
        if power != onBattery {
            onBattery = power
            scheduleTimer()
        }
        if pairing != nil && now.timeIntervalSince(lastSync) >= (onBattery ? 120 : 60) {
            syncNow()
        }
    }
    func rows(for day: String?, includeHidden: Bool = false, includeRemote: Bool = false, reportTime: ReportTime? = nil) -> [ActivityRow] {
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
            for b in buckets.filter({ day == nil || $0.day == day }).flatMap({ $0.projected(merge: mergeBrowsers) }) {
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
                let suffix = b.sourceBrowser.map { "|" + $0 } ?? ""
                var group = device + "|" + key + suffix
                if all && mergeDevices {
                    let shared = b.kind + "|" + match + suffix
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
                result[group]?.summed += reportTime?.seconds(b.foreground, b.background) ?? timing.seconds(b.foreground, b.background)
            }
        }
        return result.values.sorted { $0.total == $1.total ? $0.name < $1.name : $0.total > $1.total }
    }
    func activityTotal(_ day: String, time: ReportTime) -> Double {
        reportBuckets.filter { $0.day == day && $0.kind == "app" && !(state.systemOverrides[$0.id] ?? $0.system) }
            .reduce(0) { $0 + time.seconds($1.foreground, $1.background) }
    }
    func hourly(_ day: String, time: ReportTime) -> [Double] {
        var hours = Array(repeating: 0.0, count: 24)
        for b in reportBuckets where b.day == day && b.kind == "app" && !(state.systemOverrides[b.id] ?? b.system) {
            hours[b.hour] += time.seconds(b.foreground, b.background)
        }
        return hours
    }
    func clearHistory() { update { $0.buckets = [:] } }
}
