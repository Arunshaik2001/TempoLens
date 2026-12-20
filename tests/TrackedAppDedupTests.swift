@main
struct TrackedAppDedupTests {
    static func main() {
        let background = TrackedApp(id: "example", name: "Example", system: false, foreground: false)
        let foreground = TrackedApp(id: "example", name: "Example", system: false, foreground: true)
        let other = TrackedApp(id: "other", name: "Example", system: false, foreground: false)
        let copies = uniqueTrackedApps([background, background, background])
        precondition(copies.count == 1 && !copies[0].foreground)
        let mixed = uniqueTrackedApps([background, foreground, background, other])
        precondition(mixed.count == 2)
        precondition(mixed.first(where: { $0.id == "example" })?.foreground == true)
        precondition(mixed.first(where: { $0.id == "other" })?.foreground == false)
        precondition(uniqueTrackedApps([]).isEmpty)
        print("Tracked app deduplication passed")
    }
}
