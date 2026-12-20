import Foundation
struct Bucket {
    var day: String
    var kind: String
    var id: String
    var name: String
    var system: Bool
    var foreground: Double
    var sourceBrowser: String? = nil
    var background: Double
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
        var second = buckets[0]
        second.id = "music"
        second.foreground = 0
        let concurrent = buckets + [second]
        precondition(WeekSummary.aggregate(concurrent, week: week, time: .background).total == 1800)
        precondition(WeekSummary.aggregate(concurrent, week: week, time: .both).total == 1920)
        let result = WeekSummary.aggregate(buckets, week: week)
        precondition(result.total == 120 && result.apps.count == 1 && result.sites.count == 1)
        precondition(WeeklyDelivery.due(now: week.end, last: nil, enabled: true, hasData: true)?.key == week.key)
        precondition(WeeklyDelivery.due(now: week.end, last: week.key, enabled: true, hasData: true) == nil)
        precondition(WeeklyDelivery.due(now: week.end, last: nil, enabled: false, hasData: true) == nil)
        print("Weekly aggregation and scheduling passed")
    }
}
