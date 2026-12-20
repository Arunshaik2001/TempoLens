import Foundation

@main struct BrowserReports {
    static func main() throws {
        let week = WeekRange(containing: Date())
        var site = Bucket(day: week.key, hour: 10, kind: "site", id: "example.org",
                          name: "example.org", system: false, foreground: 60)
        precondition(site.projected(merge: false).first?.sourceBrowser == "Unknown browser")
        site.browserTimes = ["Brave": BrowserTime(foreground: 60), "Safari": BrowserTime(background: 60)]
        let roundTrip = try JSONDecoder().decode(Bucket.self, from: JSONEncoder().encode(site))
        precondition(roundTrip == site)
        let merged = WeekSummary.aggregate(site.projected(merge: true), week: week, time: .both)
        let split = WeekSummary.aggregate(site.projected(merge: false), week: week, time: .both)
        precondition(merged.total == 0 && merged.sites.count == 1 && merged.sites.first?.seconds == 60)
        precondition(split.total == 0 && split.sites.count == 2 && split.sites.allSatisfy { $0.seconds == 60 })
        precondition(Set(split.sites.map { $0.name }) == ["example.org · Brave", "example.org · Safari"])
        print("Swift browser attribution, grouping and bucket round trip passed")
    }
}
