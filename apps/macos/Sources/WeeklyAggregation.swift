import Foundation

enum ReportTime: String, CaseIterable, Identifiable {
    case foreground = "Foreground time", background = "Background time", both = "Both"
    var id: String { rawValue }
    func seconds(_ foreground: Double, _ background: Double) -> Double {
        switch self {
        case .foreground: return foreground
        case .background: return background
        case .both: return foreground + background
        }
    }
}

struct CoverageTotal {
    var seconds: Double = 0
    var estimated = false
}

// App durations are independent. Report totals measure the union of their
// intervals, including across devices, so a moment is counted only once.
enum ReportCoverage {
    private static func union(_ spans: [ActivitySpan]) -> Double {
        let ordered = spans.filter { $0.start.isFinite && $0.end.isFinite && $0.end > $0.start }
            .sorted { $0.start < $1.start }
        guard let first = ordered.first else { return 0 }
        var start = first.start, end = first.end, total = 0.0
        for span in ordered.dropFirst() {
            if span.start <= end { end = max(end, span.end) }
            else { total += end - start; start = span.start; end = span.end }
        }
        return total + end - start
    }

    static func total(_ buckets: [Bucket], time: ReportTime, overrides: [String: Bool] = [:], kind: String = "app") -> CoverageTotal {
        let apps = buckets.filter { $0.kind == kind && (kind != "app" || !(overrides[$0.id] ?? $0.system)) }
        var all: [ActivitySpan] = []
        var extra = 0.0
        var estimated = false
        for group in Dictionary(grouping: apps, by: { "\($0.day)|\($0.hour)" }).values {
            var spans: [ActivitySpan] = []
            var legacyForeground = 0.0, legacyLongest = 0.0
            for b in group {
                let recorded = (b.spans ?? []).filter { $0.start.isFinite && $0.end.isFinite && $0.end > $0.start }
                let fg = recorded.filter(\.foreground).reduce(0) { $0 + $1.end - $1.start }
                let bg = recorded.filter { !$0.foreground }.reduce(0) { $0 + $1.end - $1.start }
                let oldFG = max(0, b.foreground - fg), oldBG = max(0, b.background - bg)
                let old = time.seconds(oldFG, oldBG)
                legacyForeground += oldFG
                legacyLongest = max(legacyLongest, old)
                spans += recorded.filter {
                    switch time {
                    case .foreground: return $0.foreground
                    case .background: return !$0.foreground
                    case .both: return true
                    }
                }
            }
            all += spans
            // Legacy buckets cannot reveal overlap. Use a conservative hourly
            // estimate and mark it as such; never sum legacy background apps.
            let legacy = min(3600, time == .foreground ? legacyForeground : legacyLongest)
            if legacy > 0.01 {
                estimated = true
                extra += max(0, legacy - union(spans))
            }
        }
        return CoverageTotal(seconds: union(all) + extra, estimated: estimated)
    }
}

struct WeekRange {
    let start: Date
    let end: Date
    static var calendar: Calendar {
        var c = Calendar(identifier: .iso8601)
        c.timeZone = .current
        return c
    }
    init(containing date: Date) {
        let c = Self.calendar
        start = c.dateInterval(of: .weekOfYear, for: date)!.start
        end = c.date(byAdding: .weekOfYear, value: 1, to: start)!
    }
    var previous: WeekRange { WeekRange(containing: start.addingTimeInterval(-1)) }
    var key: String {
        let p = Self.calendar.dateComponents([.year, .month, .day], from: start)
        return String(format: "%04d-%02d-%02d", p.year!, p.month!, p.day!)
    }
    var title: String {
        let last = end.addingTimeInterval(-1)
        return start.formatted(date: .abbreviated, time: .omitted) + " – " + last.formatted(date: .abbreviated, time: .omitted)
    }
}
struct WeekRank: Identifiable {
    var id: String
    var name: String
    var seconds: Double
}
struct WeekSummary {
    var total: Double = 0
    var apps: [WeekRank] = []
    var sites: [WeekRank] = []
    var hasData = false
    var estimated = false
    static func aggregate(_ buckets: [Bucket], week: WeekRange, overrides: [String: Bool] = [:], time: ReportTime = .foreground) -> WeekSummary {
        let end = WeekRange(containing: week.end).key
        var result = WeekSummary()
        let selected = buckets.filter { $0.day >= week.key && $0.day < end }
        let coverage = ReportCoverage.total(selected, time: time, overrides: overrides)
        result.total = coverage.seconds
        result.estimated = coverage.estimated
        var apps: [String: WeekRank] = [:], sites: [String: WeekRank] = [:]
        for b in buckets where b.day >= week.key && b.day < end {
            result.hasData = true
            if b.kind == "app" {
                if overrides[b.id] ?? b.system { continue }
                var r = apps[b.id] ?? WeekRank(id: b.id, name: b.name, seconds: 0)
                r.seconds += time.seconds(b.foreground, b.background)
                apps[b.id] = r
            } else if b.kind == "site" {
                let domain = b.id.lowercased()
                guard !domain.isEmpty, domain.allSatisfy({ $0.isLetter || $0.isNumber || $0 == "." || $0 == "-" || $0 == ":" }) else { continue }
                var r = sites[domain] ?? WeekRank(id: domain, name: domain, seconds: 0)
                r.seconds += time.seconds(b.foreground, b.background)
                sites[domain] = r
            }
        }
        func ranked(_ values: [String: WeekRank]) -> [WeekRank] {
            values.values.filter { $0.seconds > 0 }.sorted {
                $0.seconds == $1.seconds ? $0.name < $1.name : $0.seconds > $1.seconds
            }
        }
        let appGroups = Dictionary(grouping: selected.filter { $0.kind == "app" }, by: \.id)
        let siteGroups = Dictionary(grouping: selected.filter { $0.kind == "site" }, by: { $0.id.lowercased() })
        for id in apps.keys {
            apps[id]?.seconds = ReportCoverage.total(appGroups[id] ?? [], time: time, overrides: overrides).seconds
        }
        for id in sites.keys {
            sites[id]?.seconds = ReportCoverage.total(siteGroups[id] ?? [], time: time, kind: "site").seconds
        }
        result.apps = ranked(apps); result.sites = ranked(sites)
        return result
    }
}
enum WeeklyDelivery {
    static func due(now: Date, last: String?, enabled: Bool, hasData: Bool) -> WeekRange? {
        let week = WeekRange(containing: now).previous
        guard enabled, hasData, last != week.key else { return nil }
        return week
    }
    static func duration(_ seconds: Double) -> String {
        let minutes = max(0, Int(seconds / 60))
        return minutes >= 60 ? "\(minutes / 60)h \(minutes % 60)m" : "\(minutes)m"
    }
}
