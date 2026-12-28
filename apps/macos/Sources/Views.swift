import SwiftUI
import AppKit
import ServiceManagement

enum SectionPage: String, CaseIterable, Identifiable {
    case today = "Today", weekly = "Weekly insights", history = "History", apps = "Applications", browsers = "Browsers", settings = "Settings"
    var id: String { rawValue }
    var icon: String {
        switch self {
        case .weekly: return "calendar.badge.clock"
        case .today: return "square.grid.2x2"
        case .history: return "clock.arrow.circlepath"
        case .apps: return "square.stack.3d.up"
        case .browsers: return "globe"
        case .settings: return "slider.horizontal.3"
        }
    }
}
struct Shell: View {
    @EnvironmentObject var tracker: Tracker
    @State private var page: SectionPage = .today
    @State private var date = Date()
    @State private var weekDate = Date()
    @AppStorage("weeklyEnabled") private var weeklyEnabled = false
    @AppStorage("appearance") private var appearance = "System"
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.colorScheme) private var systemScheme
    private var night: Bool { (colorScheme ?? systemScheme) == .dark }
    private var colorScheme: ColorScheme? {
        appearance == "Dark" ? .dark : appearance == "Light" ? .light : nil
    }
    private func smooth<Value>(_ binding: Binding<Value>) -> Binding<Value> {
        Binding(get: { binding.wrappedValue }, set: { value in
            withAnimation(TempoMotion.selection(reduceMotion: reduceMotion)) {
                binding.wrappedValue = value
            }
        })
    }
    var body: some View {
        HStack(spacing: 0) {
            sidebar
            Rectangle().fill(Ink.line).frame(width: 1)
            ScrollView {
                VStack(alignment: .leading, spacing: 24) {
                    switch page {
                    case .weekly: weeklyReport
                    case .today, .history: report
                    case .apps: applications
                    case .browsers: browserPage
                    case .settings: settings
                    }
                }
                .padding(.horizontal, 32).padding(.top, 36).padding(.bottom, 32)
                .frame(maxWidth: 1200, alignment: .leading)
                .frame(maxWidth: .infinity, alignment: .topLeading)
            }.background { DashboardCanvas() }
        }
        .frame(minWidth: 930, minHeight: 650)
        .foregroundStyle(Ink.text).preferredColorScheme(colorScheme)
        .background(Ink.bg)
        .onReceive(WeeklyRoute.shared.$weekKey.compactMap { $0 }) { key in
            let formatter = DateFormatter()
            formatter.locale = Locale(identifier: "en_US_POSIX")
            formatter.dateFormat = "yyyy-MM-dd"
            if let date = formatter.date(from: key) { weekDate = date; page = .weekly }
            WeeklyRoute.shared.weekKey = nil
        }
        .onReceive(NotificationCenter.default.publisher(for: .weeklySettingsChanged)) { _ in
            weeklyEnabled = UserDefaults.standard.bool(forKey: "weeklyEnabled")
        }
    }
    var sidebar: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: 10) {
                BrandMark(size: 34)
                VStack(alignment: .leading, spacing: 2) {
                    Text("TempoLens").font(.system(size: 17, weight: .bold, design: .rounded))
                    Text("Activity monitor").font(.system(size: 11)).foregroundStyle(Ink.muted)
                }
            }.padding(.horizontal, 18).padding(.top, 48).padding(.bottom, 35)
            Eyebrow(title: "Workspace").padding(.horizontal, 20).padding(.bottom, 10)
            ForEach(SectionPage.allCases) { item in
                Button {
                    if item == .today { date = Date() }
                    if item == .weekly { weekDate = Date() }
                    withAnimation(TempoMotion.selection(reduceMotion: reduceMotion)) { page = item }
                } label: {
                    HStack(spacing: 12) {
                        Image(systemName: item.icon).font(.system(size: 15, weight: .medium)).frame(width: 20)
                        Text(item.rawValue).font(.system(size: 13, weight: page == item ? .semibold : .medium))
                        Spacer()
                    }
                    .foregroundStyle(page == item ? Ink.text : Ink.muted)
                    .padding(.horizontal, 12).frame(height: 37)
                    .background(page == item ? (night ? Ink.selection : Ink.accent.opacity(0.16)) : .clear, in: RoundedRectangle(cornerRadius: 9))
                    .overlay(alignment: .leading) {
                        if page == item { Capsule().fill(Ink.accent).frame(width: 3, height: 17).padding(.leading, 2) }
                    }
                }.buttonStyle(.plain).padding(.horizontal, 10).padding(.bottom, 3)
            }
            Spacer()
            VStack(alignment: .leading, spacing: 10) {
                HStack(spacing: 8) {
                    StatusDot(color: tracker.state.paused ? .orange : Ink.mint)
                    Text(tracker.state.paused ? "Tracking paused" : "Tracking enabled")
                        .font(.system(size: 12, weight: .semibold))
                }
                Button(tracker.state.paused ? "Resume tracking" : "Pause tracking") {
                    tracker.update { $0.paused.toggle() }
                }.buttonStyle(.plain).font(.system(size: 11)).foregroundStyle(Ink.muted)
            }.padding(14)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(Ink.card, in: RoundedRectangle(cornerRadius: 12))
                .overlay(RoundedRectangle(cornerRadius: 12).stroke(Ink.line))
                .padding(14)
        }.frame(width: 205).frame(maxHeight: .infinity).background(Ink.side)
    }
    func heading(_ title: String, _ subtitle: String) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title).font(.system(size: 32, weight: .bold, design: .rounded)).tracking(-1.1)
            Text(subtitle).font(.system(size: 14)).foregroundStyle(Ink.muted)
        }
    }
    @AppStorage("reportTimeToday") private var todayTime = ReportTime.foreground
    @AppStorage("reportTimeWeekly") private var weeklyTime = ReportTime.foreground
    @AppStorage("reportTimeHistory") private var historyTime = ReportTime.foreground
    private var reportTime: ReportTime {
        switch page {
        case .weekly: return weeklyTime
        case .history: return historyTime
        default: return todayTime
        }
    }
    private var reportTimeMenu: some View {
        Menu {
            ForEach(ReportTime.allCases) { option in
                Button {
                    withAnimation(TempoMotion.selection(reduceMotion: reduceMotion)) {
                        switch page {
                        case .weekly: weeklyTime = option
                        case .history: historyTime = option
                        default: todayTime = option
                        }
                    }
                } label: {
                    if option == reportTime { Label(option.rawValue, systemImage: "checkmark") }
                    else { Text(option.rawValue) }
                }
            }
        } label: {
            HStack(spacing: 5) {
                Text(reportTime.rawValue.uppercased()).font(.system(size: 10, weight: .bold)).tracking(1)
                Image(systemName: "chevron.down").font(.system(size: 9, weight: .semibold))
            }.foregroundStyle(Ink.accent).contentShape(Rectangle())
        }.menuStyle(.borderlessButton).menuIndicator(.hidden).fixedSize()
    }
    var weeklyReport: some View {
        let week = WeekRange(containing: weekDate)
        let projected = tracker.reportBuckets.flatMap { $0.projected(merge: tracker.mergeBrowsers) }
        let current = WeekSummary.aggregate(projected, week: week, overrides: tracker.state.systemOverrides, time: reportTime)
        let prior = WeekSummary.aggregate(projected, week: week.previous, overrides: tracker.state.systemOverrides, time: reportTime)
        return VStack(alignment: .leading, spacing: 20) {
            heading("Weekly insights", "Activity by week.")
            HStack {
                Button("Previous") { weekDate = week.previous.start }
                Text(week.title).font(.headline)
                Button("Next") { weekDate = week.end }
                    .disabled(week.end >= WeekRange(containing: Date()).end)
            }
            if !tracker.remoteDevices.isEmpty {
                Picker("Devices", selection: $tracker.reportDevice) {
                    Text("All devices").tag("all")
                    Text("This Mac").tag("local")
                    ForEach(tracker.remoteDevices.values.sorted { $0.name < $1.name }) { device in
                        Text(device.name + " · " + device.platform).tag(device.id)
                    }
                }.pickerStyle(.menu).frame(maxWidth: 280)
            }
            browserMergeControl
            VStack(alignment: .leading, spacing: 8) {
                HStack(spacing: 6) {
                    reportTimeMenu
                    ReportTimeInfo(mode: reportTime)
                }
                Text(WeeklyDelivery.duration(current.total))
                    .font(.system(size: 38, weight: .bold, design: .rounded)).monospacedDigit()
                if prior.hasData {
                    Text("Prior week: " + WeeklyDelivery.duration(prior.total) + " · " +
                         (current.total >= prior.total ? "+" : "−") +
                         WeeklyDelivery.duration(abs(current.total - prior.total)))
                }
            }.padding(20).frame(maxWidth: .infinity, alignment: .leading).panel()
            rankingPair(weeklyRows(current.apps, kind: "app"), weeklyRows(current.sites, kind: "site"))
            Text("Website time is included in browser time. Totals sum devices in the selected scope. Visit counts are unavailable in hourly history. Offline devices may have incomplete data.")
                .font(.system(size: 13)).foregroundStyle(Ink.muted)
        }
    }
    func weeklyRows(_ ranks: [WeekRank], kind: String) -> [ActivityRow] {
        ranks.map { rank in
            var row = ActivityRow(id: kind + ":" + rank.id, name: rank.name, kind: kind,
                system: false, foreground: rank.seconds, background: 0, mode: .foreground,
                keys: [kind + ":" + (rank.id.components(separatedBy: " · ").first ?? rank.id)], deviceID: "local")
            row.summed = rank.seconds
            return row
        }
    }
    @State private var expandedLists: Set<String> = []
    @ViewBuilder func limitedList<T: Identifiable, Content: View>(
        _ items: [T], key: String, @ViewBuilder content: @escaping (T) -> Content
    ) -> some View {
        let expanded = expandedLists.contains(key)
        ForEach(Array((expanded ? items : Array(items.prefix(10)))), content: content)
            .transition(.opacity)
        if items.count > 10 {
            Button {
                withAnimation(TempoMotion.selection(reduceMotion: reduceMotion)) {
                    if expanded { expandedLists.remove(key) } else { expandedLists.insert(key) }
                }
            } label: {
                HStack(spacing: 6) {
                    Text(expanded ? "Show less" : "Show more · \(items.count)")
                    Image(systemName: expanded ? "chevron.up" : "chevron.down")
                }.font(.system(size: 12, weight: .semibold)).foregroundStyle(Ink.accent)
                .frame(maxWidth: .infinity).padding(.vertical, 9)
                .background(Ink.accent.opacity(0.09), in: RoundedRectangle(cornerRadius: 9))
            }.buttonStyle(.plain)
        }
    }
    var report: some View {
        let selected = tracker.day(page == .today ? Date() : date)
        let rows = tracker.rows(for: selected, includeRemote: true, reportTime: reportTime)
        let apps = rows.filter { $0.kind == "app" && $0.total > 0 }
        let sites = rows.filter { $0.kind == "site" && $0.total > 0 }
        return VStack(alignment: .leading, spacing: 22) {
            HStack(alignment: .center) {
                heading(page == .today ? "Today" : "History", page == .today ? "Your activity at a glance." : "Explore your past activity.")
                Spacer()
                if page == .history {
                    DatePicker("", selection: $date, in: ...Date(), displayedComponents: .date).labelsHidden()
                } else {
                    Label(Date.now.formatted(.dateTime.weekday(.abbreviated).month(.abbreviated).day()), systemImage: "calendar")
                        .font(.system(size: 12, weight: .medium)).foregroundStyle(Ink.muted)
                        .padding(.horizontal, 12).padding(.vertical, 8)
                        .background(Ink.card, in: Capsule())
                }
            }
            mergeControl
            hero(selected)
            if tracker.reportDevice == "all" && !tracker.mergeDevices && !tracker.remoteDevices.isEmpty {
                ForEach(["local"] + tracker.remoteDevices.values.sorted { $0.name < $1.name }.map(\.id), id: \.self) { device in
                    DisclosureGroup(isExpanded: smooth(Binding(
                        get: { reportExpanded.contains(device) },
                        set: { if $0 { reportExpanded.insert(device) } else { reportExpanded.remove(device) } }
                    ))) {
                        rankingPair(apps.filter { $0.deviceID == device }, sites.filter { $0.deviceID == device })
                            .padding(.top, 12)
                    } label: {
                        Label(deviceTitle(device), systemImage: device == "local" ? "laptopcomputer" : "desktopcomputer")
                            .font(.system(size: 17, weight: .semibold)).foregroundStyle(Ink.text)
                    }.padding(16).panel()
                }
            } else {
                rankingPair(apps, sites)
            }
            HStack(spacing: 8) {
                Image(systemName: "info.circle").foregroundStyle(Ink.muted)
                Text("Websites are included in browser app time. Background time counts open apps while the Mac is awake and unlocked, including idle time.")
                    .font(.system(size: 12)).foregroundStyle(Ink.muted)
            }
        }
    }
    var browserMergeControl: some View {
        Toggle("Merge websites across browsers", isOn: smooth($tracker.mergeBrowsers))
            .toggleStyle(SmoothSwitchStyle())
            .help("Count each domain once per device or show a row for each browser.")
    }
    @ViewBuilder var mergeControl: some View {
        browserMergeControl
            if !tracker.remoteDevices.isEmpty {
                Picker("Devices", selection: smooth($tracker.reportDevice)) {
                    Text("All devices").tag("all")
                    Text("This Mac").tag("local")
                    ForEach(tracker.remoteDevices.values.sorted { $0.name < $1.name }) { device in
                        Text(device.name + " · " + device.platform).tag(device.id)
                    }
                }.pickerStyle(.menu).frame(maxWidth: 280, alignment: .leading)
            }

        if !tracker.remoteDevices.isEmpty && tracker.reportDevice == "all" {
            Toggle("Merge matching apps and websites", isOn: smooth(Binding(
                get: { tracker.mergeDevices },
                set: { tracker.mergeDevices = $0 }
            ))).toggleStyle(SmoothSwitchStyle())
                .help("Combine matching entries across devices. Turn off to view each device separately.")
        }
    }
    func hero(_ day: String) -> some View {
        let hours = tracker.hourly(day, time: reportTime)
        return HStack(alignment: .center, spacing: 24) {
            VStack(alignment: .leading, spacing: 9) {
                HStack(spacing: 6) {
                    reportTimeMenu
                    ReportTimeInfo(mode: reportTime)
                }
                Text(duration(tracker.activityTotal(day, time: reportTime)))
                    .font(.system(size: 43, weight: .semibold, design: .rounded)).tracking(-2)
                    .contentTransition(.numericText())
                if night, let peak = hours.max(), peak > 0, let hour = hours.firstIndex(of: peak) {
                    Text(String(format: "Peak %02d:00 · ", hour) + duration(peak))
                        .font(.system(size: 12, weight: .semibold)).foregroundStyle(Ink.mint)
                }
            }.frame(minWidth: 185, alignment: .leading).zIndex(1)
            HourChart(hours: hours).frame(maxWidth: .infinity)
        }.padding(24).frame(maxWidth: .infinity, minHeight: 175, alignment: .leading)
            .background {
                RoundedRectangle(cornerRadius: 20).fill(LinearGradient(colors: night ? [
                    Color(red: 0.19, green: 0.16, blue: 0.32),
                    Color(red: 0.13, green: 0.15, blue: 0.25),
                    Color(red: 0.08, green: 0.20, blue: 0.26)
                ] : [Ink.card, Ink.card], startPoint: .topLeading, endPoint: .bottomTrailing))
            }.overlay(RoundedRectangle(cornerRadius: 20).stroke(Ink.line))
    }
    func rankingPair(_ apps: [ActivityRow], _ sites: [ActivityRow]) -> some View {
        ViewThatFits(in: .horizontal) {
            HStack(alignment: .top, spacing: 16) {
                ranking("Applications", icon: "square.stack.3d.up", rows: apps, tint: Ink.accent).frame(minWidth: 280)
                ranking("Websites", icon: "globe", rows: sites, tint: Ink.blue).frame(minWidth: 280)
            }
            VStack(alignment: .leading, spacing: 16) {
                ranking("Applications", icon: "square.stack.3d.up", rows: apps, tint: Ink.accent)
                ranking("Websites", icon: "globe", rows: sites, tint: Ink.blue)
            }
        }
    }
    func ranking(_ title: String, icon: String, rows: [ActivityRow], tint: Color) -> some View {
        VStack(alignment: .leading, spacing: 15) {
            HStack(spacing: 8) {
                Image(systemName: icon).foregroundStyle(tint)
                Text(title).font(.system(size: 16, weight: .semibold))
                Spacer()
                Text("TOP").font(.system(size: 9, weight: .bold)).tracking(1).foregroundStyle(Ink.muted)
            }
            if rows.isEmpty {
                VStack(alignment: .leading, spacing: 7) {
                    Image(systemName: icon).font(.system(size: 24)).foregroundStyle(tint.opacity(0.7))
                    Text("No activity yet").font(.system(size: 14, weight: .semibold))
                    Text(title == "Websites" ? "Connect your browser to see sites here." : "Use your Mac to begin collecting activity.")
                        .font(.system(size: 12)).foregroundStyle(Ink.muted)
                }.frame(maxWidth: .infinity, minHeight: 135, alignment: .leading)
            } else {
                limitedList(rows, key: page.rawValue + ":" + title) { row in
                    VStack(spacing: 7) {
                        HStack(spacing: 10) {
                            ItemIcon(row: row)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(row.name).font(.system(size: 13, weight: .medium)).lineLimit(1)
                            }
                            Spacer(minLength: 4)
                            Text(duration(row.total)).font(.system(size: 12, weight: .semibold, design: .rounded))
                                .foregroundStyle(night ? tint : Ink.muted).monospacedDigit()
                        }
                        GeometryReader { geo in
                            Capsule().fill(Ink.line)
                            Capsule().fill(LinearGradient(
                                colors: night ? [tint.opacity(0.74), tint] : [tint.opacity(0.8), tint.opacity(0.8)],
                                startPoint: .leading, endPoint: .trailing))
                                .frame(width: max(3, geo.size.width * row.total / max(1, rows.first?.total ?? 1)))
                        }.frame(height: 4)
                    }
                    .help(row.name + " · " + exactDuration(row.total))
                }
            }
        }.padding(18).frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading).panel()
    }
    @State private var search = ""
    @State private var itemKind = "app"
    @State private var expandedDevices: Set<String> = ["local"]
    @State private var reportExpanded: Set<String> = ["local"]
    func deviceTitle(_ id: String) -> String {
        if id == "local" { return "This Mac" }
        if let device = tracker.remoteDevices[id] { return device.name + " · " + device.platform }
        return "Device"
    }
    func activityItem(_ row: ActivityRow) -> some View {
        HStack(spacing: 12) {
            ItemIcon(row: row)
            VStack(alignment: .leading, spacing: 3) {
                Text(row.name).font(.system(size: 14, weight: .semibold))
                Text((row.system ? "System" : row.kind.capitalized) + " · " + duration(row.foreground) + " foreground")
                    .font(.system(size: 11)).foregroundStyle(Ink.muted)
            }
            Spacer()
            Picker("Timing", selection: smooth(Binding<TrackingMode?>(
                get: { tracker.commonMode(row.keys) },
                set: { choice in
                    if let choice = choice { tracker.setModes(row.keys, choice) }
                }
            ))) {
                if tracker.commonMode(row.keys) == nil {
                    Text("Mixed").tag(nil as TrackingMode?)
                }
                ForEach(TrackingMode.allCases) { mode in
                    Text(mode.rawValue).tag(Optional(mode))
                }
            }.labelsHidden().frame(width: 150)
        }.padding(12).panel()
            .contextMenu {
                if row.kind == "app" {
                    Button(row.system ? "Mark as user app" : "Mark as system app") {
                        tracker.update { state in
                            for key in row.keys { state.systemOverrides[String(key.dropFirst(4))] = !row.system }
                        }
                    }
                }
            }
    }
    var applications: some View {
        let all = tracker.rows(for: nil, includeHidden: true, includeRemote: true)
        let filtered = all.filter {
            $0.kind == itemKind && (!$0.system || !tracker.state.hideSystem)
                && (search.isEmpty || $0.name.localizedCaseInsensitiveContains(search))
        }
        return VStack(alignment: .leading, spacing: 18) {
            heading("Applications", "Choose how installed apps and websites contribute to reports.")
            mergeControl
            SmoothSegments(titles: [("Applications", "app"), ("Websites", "site")], selection: $itemKind)
                .frame(maxWidth: 320)
                .onChange(of: itemKind) { _, _ in search = "" }
            HStack {
                TextField(itemKind == "app" ? "Search applications" : "Search websites", text: $search)
                    .textFieldStyle(.roundedBorder)
                if itemKind == "app" {
                    Toggle("Hide system apps", isOn: smooth(Binding(get: { tracker.state.hideSystem }, set: { v in tracker.update { $0.hideSystem = v } })))
                        .toggleStyle(SmoothSwitchStyle()).fixedSize()
                }
            }
            Eyebrow(title: "\(filtered.count) \(itemKind == "app" ? "applications" : "websites")")
            if filtered.isEmpty {
                Text(itemKind == "app" ? "No matching applications yet." : "No matching websites yet.")
                    .foregroundStyle(Ink.muted).padding(16)
            }
            if tracker.reportDevice == "all" && !tracker.mergeDevices && !tracker.remoteDevices.isEmpty {
                let devices = ["local"] + tracker.remoteDevices.values.sorted { $0.name < $1.name }.map(\.id)
                ForEach(devices, id: \.self) { device in
                    let rows = filtered.filter { $0.deviceID == device }
                    if !rows.isEmpty {
                        DisclosureGroup(isExpanded: smooth(Binding(
                            get: { !search.isEmpty || expandedDevices.contains(device) },
                            set: { if $0 { expandedDevices.insert(device) } else { expandedDevices.remove(device) } }
                        ))) {
                            VStack(spacing: 8) {
                                limitedList(rows, key: "applications:" + itemKind + ":" + device) { activityItem($0) }
                            }.padding(.top, 10)
                        } label: {
                            HStack(spacing: 10) {
                                Image(systemName: device == "local" ? "laptopcomputer" : "desktopcomputer")
                                    .foregroundStyle(Ink.accent)
                                Text(deviceTitle(device)).font(.system(size: 15, weight: .semibold))
                                Spacer()
                                Text("\(rows.count) items").font(.system(size: 12)).foregroundStyle(Ink.muted)
                            }.padding(.vertical, 8)
                        }
                    }
                }
            } else {
                limitedList(filtered, key: "applications:" + itemKind + ":all") { activityItem($0) }
            }
        }
    }
    @State private var storeError: String?
    private func openStore(_ browser: URL, firefox: Bool) {
        tracker.installHosts()
        guard let url = firefox ? URL(string: "https://addons.mozilla.org/firefox/addon/tempolens/") : chromeStoreURL() else {
            storeError = "The store link is unavailable. Please update TempoLens."
            return
        }
        NSWorkspace.shared.open([url], withApplicationAt: browser, configuration: NSWorkspace.OpenConfiguration()) { _, error in
            if let error { DispatchQueue.main.async { storeError = error.localizedDescription } }
        }
    }
    private func chromeStoreURL() -> URL? {
        guard let file = Bundle.main.url(forResource: "store-extension-id", withExtension: "txt"),
              let raw = try? String(contentsOf: file, encoding: .utf8),
              case let id = raw.trimmingCharacters(in: .whitespacesAndNewlines),
              id.range(of: "^[a-p]{32}$", options: .regularExpression) != nil else { return nil }
        return URL(string: "https://chromewebstore.google.com/detail/tempolens/" + id)
    }
    var browserPage: some View {
        VStack(alignment: .leading, spacing: 18) {
            heading("Browsers", "Connect the extension to collect website activity.")
            ForEach(["Brave", "Chrome", "Firefox"], id: \.self) { name in
                let id = name == "Firefox" ? "org.mozilla.firefox" : name == "Brave" ? "com.brave.Browser" : "com.google.Chrome"
                let browser = NSWorkspace.shared.urlForApplication(withBundleIdentifier: id)
                VStack(alignment: .leading, spacing: 14) {
                    HStack {
                        Image(systemName: "globe.americas.fill").font(.system(size: 22)).foregroundStyle(Ink.accent)
                        Text(name).font(.system(size: 19, weight: .semibold))
                        Spacer()
                        StatusDot(color: tracker.connected(name) ? Ink.mint : .orange)
                        Text(browser != nil ? tracker.browserStatus(name) : "Not installed")
                            .font(.system(size: 12)).foregroundStyle(Ink.muted)
                    }
                    Button(name == "Firefox" ? "Open Firefox Add-ons" : "Open Chrome Web Store") {
                        if let browser { openStore(browser, firefox: name == "Firefox") }
                    }.buttonStyle(.borderedProminent).disabled(browser == nil)
                }.padding(20).panel()
            }
            VStack(alignment: .leading, spacing: 8) {
                Eyebrow(title: "Setup")
                Text("Install TempoLens in each browser profile you want to track, then check the connection in the extension popup.")
                    .font(.system(size: 13)).foregroundStyle(Ink.muted)
                Text(tracker.setupMessage).font(.system(size: 11)).foregroundStyle(Ink.muted)
            }.padding(18).panel()
        }.alert("Could not open browser setup", isPresented: Binding(
            get: { storeError != nil }, set: { if !$0 { storeError = nil } }
        )) {
            Button("OK", role: .cancel) { storeError = nil }
        } message: { Text(storeError ?? "") }
    }
    @State private var pairingCode = ""
    @State private var replacingPairing = false
    @State private var generateCode = false
    @State private var serverAddress = ""
    @State private var allowedPeer = ""
    @State private var copiedCode = false
    @State private var confirmResetCode = false
    private var syncTransportDescription: String {
        switch tracker.syncTransport {
        case .local: return "Connect both devices to the same reachable local network."
        case .tailscale: return "Install Tailscale on both devices and sign into the same tailnet. They can be on different networks."
        case .vpn: return "Connect both devices to your VPN. Enter both VPN IPv4 addresses on the device hosting sync."
        }
    }
    var syncSettings: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                Text("Device sync").font(.system(size: 16, weight: .semibold))
                Spacer()
                Text(tracker.syncStatus).font(.system(size: 11)).foregroundStyle(Ink.muted)
            }
            Text("Generate a code on one device and enter it on the other. Use the same network mode on both.")
                .font(.system(size: 12)).foregroundStyle(Ink.muted)
            SmoothSegments(titles: [("Generate pairing code", true), ("Enter pairing code", false)],
                selection: smooth($generateCode)).frame(maxWidth: 440)
                .onAppear { generateCode = tracker.syncHost != nil }
                .onChange(of: generateCode) { _ in
                    pairingCode = ""
                    copiedCode = false
                    replacingPairing = false
                }
            SmoothSegments(titles: SyncTransport.allCases.map { ($0.title, $0) }, selection: smooth(Binding(
                get: { tracker.syncTransport },
                set: { transport in
                    pairingCode = ""
                    replacingPairing = false
                    serverAddress = ""
                    allowedPeer = ""
                    tracker.selectTransport(transport)
                }
            ))).frame(maxWidth: 460).disabled(tracker.syncHost != nil)
            Text(syncTransportDescription)
                .font(.system(size: 13)).foregroundStyle(Ink.muted)
            if generateCode {
                hostControls
            } else if tracker.syncHost != nil {
                Text("Stop hosting to connect to another device. Existing clients will stop syncing.")
                    .font(.system(size: 12)).foregroundStyle(Ink.muted)
                Button("Stop hosting") { tracker.stopHosting() }
            } else if tracker.pairing == nil || replacingPairing {
                Text("Paste a code from a device you trust. Pairing shares your activity and app icons with the server.")
                    .font(.system(size: 12)).foregroundStyle(Ink.muted)
                SecureField("Paste pairing code", text: $pairingCode).textFieldStyle(.roundedBorder)
                HStack {
                    Button("Pair device") {
                        if tracker.pair(pairingCode) {
                            pairingCode = ""
                            replacingPairing = false
                        }
                    }.disabled(pairingCode.isEmpty)
                    if replacingPairing {
                        Button("Cancel") { pairingCode = ""; replacingPairing = false }
                    }
                }
            } else {
                HStack {
                    Button("Sync now") { tracker.syncNow() }.disabled(tracker.syncInFlight)
                    Button("Replace pairing") { replacingPairing = true }
                    Button("Disconnect and keep history") { tracker.unpair() }
                }
            }
        }.padding(20).panel()
    }
    @ViewBuilder private var hostControls: some View {
        if tracker.pairing != nil {
            Text("Already connected to a server in this mode. Disconnect under Enter pairing code to host here. Your history will stay visible.")
                .font(.system(size: 12)).foregroundStyle(Ink.muted)
            Button("Manage connection") { generateCode = false }
        } else if let server = tracker.syncHost {
            if !tracker.hostCode.isEmpty {
                Text("On your other device, choose Enter pairing code. Keep this code private.")
                    .font(.system(size: 12)).foregroundStyle(Ink.muted)
                HStack {
                    Button(copiedCode ? "Copied" : "Copy pairing code") {
                        NSPasteboard.general.clearContents()
                        copiedCode = NSPasteboard.general.setString(tracker.hostCode, forType: .string)
                    }.buttonStyle(.borderedProminent)
                    Button("Reset pairing code") { confirmResetCode = true }
                        .alert("Reset pairing code?", isPresented: $confirmResetCode) {
                            Button("Reset", role: .destructive) {
                                copiedCode = false
                                server.send(["reset": true])
                            }
                            Button("Cancel", role: .cancel) {}
                        } message: { Text("All clients will need to pair again.") }
                }
                ForEach(Array(tracker.remoteDevices.values).sorted { $0.name < $1.name }) { device in
                    Text(device.name + " · " + device.platform).font(.system(size: 12))
                }
            }
            Button("Stop hosting") { tracker.stopHosting(); copiedCode = false }
        } else {
            Text("Keep TempoLens running on this Mac so paired devices can sync with it.")
                .font(.system(size: 12)).foregroundStyle(Ink.muted)
            if tracker.syncTransport == .vpn {
                TextField("This Mac’s VPN IPv4 address", text: $serverAddress)
                TextField("Other device’s VPN IPv4 address", text: $allowedPeer)
            } else {
                TextField("This Mac’s IPv4 address (automatic)", text: $serverAddress)
                    .textFieldStyle(.roundedBorder).frame(maxWidth: 300)
            }
            Button("Enable sync server") {
                copiedCode = false
                tracker.startHosting(address: serverAddress, peer: allowedPeer)
            }.disabled(tracker.syncInFlight || (tracker.syncTransport == .vpn && (serverAddress.isEmpty || allowedPeer.isEmpty)))
        }
    }

    @State private var confirmClear = false
    @State private var loginEnabled = false
    @State private var loginApproval = false
    @State private var loginError = ""
    private func refreshLoginStatus() {
        let status = SMAppService.mainApp.status
        loginEnabled = status == .enabled || status == .requiresApproval
        loginApproval = status == .requiresApproval
    }
    private func setLoginEnabled(_ enabled: Bool) {
        do {
            if enabled { try SMAppService.mainApp.register() }
            else { try SMAppService.mainApp.unregister() }
            loginError = ""
        } catch {
            loginError = error.localizedDescription
        }
        refreshLoginStatus()
    }
    var settings: some View {
        VStack(alignment: .leading, spacing: 18) {
            heading("Settings", "Control tracking and local data.")
            syncSettings
            Toggle("Weekly insight notifications", isOn: Binding(get: { weeklyEnabled }, set: { tracker.setWeeklyNotifications($0) }))
                .padding(20).panel()
            VStack(alignment: .leading, spacing: 12) {
                Text("Appearance").font(.system(size: 16, weight: .semibold))
                SmoothSegments(titles: [("System", "System"), ("Light", "Light"), ("Dark", "Dark")], selection: $appearance)
                    .frame(maxWidth: 320)
            }.padding(20).panel()
            VStack(alignment: .leading, spacing: 8) {
                Toggle("Start TempoLens at login", isOn: Binding(get: { loginEnabled }, set: setLoginEnabled))
                    .toggleStyle(SmoothSwitchStyle())
                if loginApproval {
                    Text("Approve TempoLens in System Settings → General → Login Items.")
                        .font(.system(size: 12)).foregroundStyle(Ink.muted)
                    Button("Open Login Items") { SMAppService.openSystemSettingsLoginItems() }
                }
                if !loginError.isEmpty {
                    Text(loginError).font(.system(size: 12)).foregroundStyle(.red)
                }
                Text("Menu bar tracking").font(.system(size: 16, weight: .semibold))
                Text("Closing or quitting the dashboard keeps tracking active. Use Stop Tracker in the menu bar to end tracking.")
                    .font(.system(size: 13)).foregroundStyle(Ink.muted)
            }.padding(20).panel().onAppear { refreshLoginStatus() }
            VStack(alignment: .leading, spacing: 8) {
                HStack {
                    Text("Power efficiency").font(.system(size: 16, weight: .semibold))
                    Spacer()
                    Label(tracker.onBattery ? "On battery" : "External power",
                          systemImage: tracker.onBattery ? "battery.50percent" : "powerplug")
                        .font(.system(size: 11)).foregroundStyle(Ink.muted)
                }
                Text("App changes are tracked as they happen. Routine checks run every 15 seconds on battery and 5 seconds on power. Sync runs about every 2 minutes on battery and every minute on power.")
                    .font(.system(size: 13)).foregroundStyle(Ink.muted)
            }.padding(20).panel()
            VStack(alignment: .leading, spacing: 18) {
                Toggle("Pause all tracking", isOn: smooth(Binding(get: { tracker.state.paused }, set: { v in tracker.update { $0.paused = v } })))
                    .toggleStyle(SmoothSwitchStyle())
                Toggle("Hide system applications", isOn: smooth(Binding(get: { tracker.state.hideSystem }, set: { v in tracker.update { $0.hideSystem = v } })))
                    .toggleStyle(SmoothSwitchStyle())
                Picker("Mark Mac idle after", selection: smooth(Binding(get: { tracker.state.idleSeconds }, set: { v in tracker.update { $0.idleSeconds = v } }))) {
                    Text("1 minute").tag(60.0)
                    Text("5 minutes").tag(300.0)
                    Text("10 minutes").tag(600.0)
                    Text("15 minutes").tag(900.0)
                }
                Text("Foreground time stops after the idle threshold. Background time continues while the Mac is awake and unlocked.")
                    .font(.system(size: 12)).foregroundStyle(Ink.muted)
            }.padding(20).panel()
            VStack(alignment: .leading, spacing: 12) {
                Text("Local history").font(.system(size: 16, weight: .semibold))
                Text("Activity is stored on this Mac in your Application Support folder.")
                    .font(.system(size: 13)).foregroundStyle(Ink.muted)
                HStack {
                    Button("Show data folder") { NSWorkspace.shared.open(tracker.root) }
                    Button("Delete history", role: .destructive) { confirmClear = true }
                }
            }.padding(20).panel()
        }.alert("Delete all activity history?", isPresented: $confirmClear) {
            Button("Delete", role: .destructive) { tracker.clearHistory() }
            Button("Cancel", role: .cancel) {}
        } message: { Text("This removes your stored activity totals.") }
    }
}
struct HourChart: View {
    @Environment(\.colorScheme) private var scheme
    private var night: Bool { scheme == .dark }
    let hours: [Double]
    @State private var hoveredHour: Int?
    @State private var revealed = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private func barColors(_ hour: Int) -> [Color] {
        if !night { return [Ink.accent, Ink.accent.opacity(0.48)] }
        if hoveredHour == hour { return [Ink.blue, Ink.mint] }
        if let peak = hours.max(), peak > 0, hours.firstIndex(of: peak) == hour {
            return [Ink.mint, Ink.mint.opacity(0.8)]
        }
        return [Color(red: 0.82, green: 0.73, blue: 1), Color(red: 0.55, green: 0.43, blue: 0.96)]
    }

    private func hourLabel(_ hour: Int) -> String {
        String(format: "%02d:00–%02d:00", hour, hour + 1)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            GeometryReader { geo in
                let maxValue = max(60, hours.max() ?? 0)
                let width = max(1, (geo.size.width - 3 * 23) / 24)
                ZStack(alignment: .bottomLeading) {
                    VStack(spacing: 0) {
                        ForEach(0..<4) { _ in
                            Rectangle().fill(Ink.line).frame(height: 1)
                            Spacer(minLength: 0)
                        }
                        Rectangle().fill(Ink.line).frame(height: 1)
                    }
                    HStack(alignment: .bottom, spacing: 3) {
                        ForEach(0..<24) { hour in
                            RoundedRectangle(cornerRadius: 3)
                                .fill(LinearGradient(colors: barColors(hour), startPoint: .top, endPoint: .bottom))
                                .opacity(hoveredHour == hour ? 1 : hours[hour] > 0 ? (night ? 1 : 0.85) : 0.18)
                                .frame(width: width, height: max(3, (geo.size.height - 5) * hours[hour] / maxValue))
                                .scaleEffect(x: 1, y: revealed ? 1 : 0.05, anchor: .bottom)
                        }
                    }
                    if let hour = hoveredHour {
                        let text = hourLabel(hour) + " · " + exactDuration(hours[hour])
                        Text(text)
                            .font(.system(size: 11, weight: .semibold, design: .rounded))
                            .foregroundStyle(Ink.text)
                            .padding(.horizontal, 9).padding(.vertical, 5)
                            .background(Ink.card, in: Capsule())
                            .overlay(Capsule().stroke(Ink.line))
                            .fixedSize()
                            .position(x: min(max(80, CGFloat(hour) * (width + 3) + width / 2), max(80, geo.size.width - 80)),
                                      y: 12)
                            .allowsHitTesting(false)
                    }
                }
                .contentShape(Rectangle())
                .onContinuousHover { phase in
                    switch phase {
                    case .active(let point):
                        hoveredHour = min(23, max(0, Int(point.x / (width + 3))))
                    case .ended: hoveredHour = nil
                    }
                }
            }.frame(height: 91)
            HStack {
                Text("00:00"); Spacer(); Text("06:00"); Spacer(); Text("12:00"); Spacer(); Text("18:00"); Spacer(); Text("24:00")
            }.font(.system(size: 9, weight: .medium, design: .rounded)).foregroundStyle(Ink.muted)
        }
        .onAppear {
            withAnimation(reduceMotion ? nil : .easeOut(duration: 0.36)) { revealed = true }
        }
        .accessibilityLabel("Hourly foreground activity")
    }
}

private struct ReportTimeInfo: View {
    @State private var hovering = false
    let mode: ReportTime
    private var hint: String {
        switch mode {
        case .foreground: return "Time using the focused app, excluding idle time."
        case .background: return "Time each app runs in the background, including idle time."
        case .both: return "Foreground plus background time, summed across apps."
        }
    }

    var body: some View {
        Image(systemName: "info.circle")
            .foregroundStyle(Ink.muted)
            .frame(width: 24, height: 24)
            .contentShape(Rectangle())
            .accessibilityLabel(hint)
            .onHover { hovering = $0 }
            .overlay(alignment: .leading) {
                if hovering {
                    Text(hint)
                        .font(.system(size: 12, weight: .medium))
                        .foregroundStyle(Ink.text)
                        .fixedSize()
                        .padding(.horizontal, 10).padding(.vertical, 7)
                        .background(Ink.card, in: RoundedRectangle(cornerRadius: 8))
                        .overlay(RoundedRectangle(cornerRadius: 8).stroke(Ink.line))
                        .offset(x: 28)
                        .allowsHitTesting(false)
                }
            }
    }
}
