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
    static func aggregate(_ buckets: [Bucket], week: WeekRange, overrides: [String: Bool] = [:], time: ReportTime = .foreground) -> WeekSummary {
        let end = WeekRange(containing: week.end).key
        var result = WeekSummary()
        var apps: [String: WeekRank] = [:], sites: [String: WeekRank] = [:]
        for b in buckets where b.day >= week.key && b.day < end {
            result.hasData = true
            if b.kind == "app" {
                if overrides[b.id] ?? b.system { continue }
                result.total += time.seconds(b.foreground, b.background)
                var r = apps[b.id] ?? WeekRank(id: b.id, name: b.name, seconds: 0)
                r.seconds += time.seconds(b.foreground, b.background)
                apps[b.id] = r
            } else if b.kind == "site" {
                let domain = b.id.lowercased()
                guard !domain.isEmpty, domain.allSatisfy({ $0.isLetter || $0.isNumber || $0 == "." || $0 == "-" || $0 == ":" }) else { continue }
                let label = domain + (b.sourceBrowser.map { " · " + $0 } ?? "")
                var r = sites[label] ?? WeekRank(id: label, name: label, seconds: 0)
                r.seconds += time.seconds(b.foreground, b.background)
                sites[label] = r
            }
        }
        func ranked(_ values: [String: WeekRank]) -> [WeekRank] {
            values.values.filter { $0.seconds > 0 }.sorted {
                $0.seconds == $1.seconds ? $0.name < $1.name : $0.seconds > $1.seconds
            }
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
