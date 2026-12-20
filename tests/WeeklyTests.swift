import Foundation
struct ActivitySpan: Codable, Equatable {
    var start: Double
    var end: Double
    var foreground: Bool
}
struct Bucket {
    var day: String
    var kind: String
    var id: String
    var name: String
    var system: Bool
    var foreground: Double
    var background: Double
    var hour: Int = 0
    var spans: [ActivitySpan]? = nil
}
@main struct WeeklyTests {
    static func main() {
        let f = DateFormatter()
        f.dateFormat = "yyyy-MM-dd"
        let monday = f.date(from: "2026-12-14")!
        let week = WeekRange(containing: monday)
        let buckets = [
            Bucket(day: week.key, kind: "app", id: "browser", name: "Browser", system: false, foreground: 120, background: 900),
            Bucket(day: week.key, kind: "site", id: "example.com", name: "Example", system: false, foreground: 120, background: 900),
            Bucket(day: week.key, kind: "app", id: "system", name: "System", system: true, foreground: 60, background: 0),
            Bucket(day: week.key, kind: "site", id: "https://example.com/path", name: "Private", system: false, foreground: 1, background: 0)
        ]
        let result = WeekSummary.aggregate(buckets, week: week)
        precondition(result.total == 120 && result.apps.count == 1 && result.sites.count == 1)
        let a = Bucket(day: week.key, kind: "app", id: "a", name: "A", system: false,
                       foreground: 60, background: 40, spans: [ActivitySpan(start: 0, end: 60, foreground: true), ActivitySpan(start: 60, end: 100, foreground: false)])
        let b = Bucket(day: week.key, kind: "app", id: "b", name: "B", system: false,
                       foreground: 0, background: 90, spans: [ActivitySpan(start: 10, end: 100, foreground: false)])
        precondition(ReportCoverage.total([a, b], time: .foreground).seconds == 60)
        precondition(ReportCoverage.total([a, b], time: .background).seconds == 90)
        precondition(ReportCoverage.total([a, b], time: .both).seconds == 100)
        precondition(!ReportCoverage.total([a, b], time: .both).estimated)
        let legacy = (0..<5).map { Bucket(day: week.key, kind: "app", id: String($0), name: "App", system: false, foreground: 0, background: 5000) }
        precondition(ReportCoverage.total(legacy, time: .background).seconds == 3600)
        precondition(ReportCoverage.total(legacy, time: .background).estimated)
        precondition(ReportCoverage.total([a, b], time: .both, overrides: ["b": true]).seconds == 100)
        precondition(WeeklyDelivery.due(now: week.end, last: nil, enabled: true, hasData: true)?.key == week.key)
        precondition(WeeklyDelivery.due(now: week.end, last: week.key, enabled: true, hasData: true) == nil)
        precondition(WeeklyDelivery.due(now: week.end, last: nil, enabled: false, hasData: true) == nil)
        print("Weekly aggregation and scheduling passed")
    }
}
