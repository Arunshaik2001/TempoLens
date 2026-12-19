import Foundation
import AppKit
import UserNotifications
import SwiftUI

enum NotificationSetup {
    static func openSettings() {
        if let url = URL(string: "x-apple.systempreferences:com.apple.Notifications-Settings.extension?id=com.tempolens.mac") {
            NSWorkspace.shared.open(url)
        }
    }
    static func firstLaunch() {
        let defaults = UserDefaults.standard
        guard !defaults.bool(forKey: "notificationSetupSeen") else { return }
        defaults.set(true, forKey: "notificationSetupSeen")
        let center = UNUserNotificationCenter.current()
        center.getNotificationSettings { settings in
            if settings.authorizationStatus == .notDetermined {
                center.requestAuthorization(options: [.alert, .sound]) { granted, _ in
                    if !granted { DispatchQueue.main.async { offerSettings() } }
                }
            } else if settings.authorizationStatus == .denied {
                DispatchQueue.main.async { offerSettings() }
            }
        }
    }
    private static func offerSettings() {
        let alert = NSAlert()
        alert.messageText = "Enable TempoLens notifications"
        alert.informativeText = "Open Notification Settings to allow alerts and sounds for weekly insights."
        alert.addButton(withTitle: "Open Notification Settings")
        alert.addButton(withTitle: "Later")
        if alert.runModal() == .alertFirstButtonReturn { openSettings() }
    }
}
final class WeeklyRoute: ObservableObject {
    static let shared = WeeklyRoute()
    @Published var weekKey: String?
}
extension Tracker {
    func sendWeeklyTest(completion: @escaping (String) -> Void) {
        let center = UNUserNotificationCenter.current()
        center.requestAuthorization(options: [.alert, .sound]) { granted, error in
            guard granted else {
                DispatchQueue.main.async { completion(error?.localizedDescription ?? "Enable TempoLens notifications in System Settings.") }
                return
            }
            DispatchQueue.main.async {
                let week = WeekRange(containing: Date()).previous
                let summary = WeekSummary.aggregate(self.reportBuckets, week: week, overrides: self.state.systemOverrides)
                let content = UNMutableNotificationContent()
                content.sound = .default
                content.title = "TempoLens weekly insights · Test"
                let apps = summary.apps.prefix(3).map { $0.name + " " + WeeklyDelivery.duration($0.seconds) }.joined(separator: ", ")
                let sites = summary.sites.prefix(3).map { $0.name + " " + WeeklyDelivery.duration($0.seconds) }.joined(separator: ", ")
                content.body = "\(WeeklyDelivery.duration(summary.total)) foreground · Apps: \(apps.isEmpty ? "None" : apps) · Sites: \(sites.isEmpty ? "None" : sites)"
                content.userInfo = ["week": week.key]
                center.add(UNNotificationRequest(identifier: "weekly-test-" + UUID().uuidString, content: content, trigger: nil)) { error in
                    DispatchQueue.main.async { completion(error?.localizedDescription ?? "Test notification sent.") }
                }
            }
        }
    }
    func setWeeklyNotifications(_ enabled: Bool) {
        guard enabled else {
            UserDefaults.standard.set(false, forKey: "weeklyEnabled")
            NotificationCenter.default.post(name: .weeklySettingsChanged, object: nil)
            return
        }
        UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound]) { granted, _ in
            DispatchQueue.main.async {
                UserDefaults.standard.set(granted, forKey: "weeklyEnabled")
                NotificationCenter.default.post(name: .weeklySettingsChanged, object: nil)
                if granted { self.checkWeeklyNotification() }
            }
        }
    }
    func checkWeeklyNotification() {
        let defaults = UserDefaults.standard
        guard defaults.bool(forKey: "weeklyEnabled") else { return }
        let week = WeekRange(containing: Date()).previous
        let summary = WeekSummary.aggregate(reportBuckets, week: week, overrides: state.systemOverrides)
        guard WeeklyDelivery.due(now: Date(), last: defaults.string(forKey: "weeklyLast"),
                                 enabled: true, hasData: summary.hasData) != nil else { return }
        let center = UNUserNotificationCenter.current()
        center.getNotificationSettings { settings in
            DispatchQueue.main.async {
                guard [.authorized, .provisional].contains(settings.authorizationStatus),
                      defaults.bool(forKey: "weeklyEnabled"),
                      defaults.string(forKey: "weeklyLast") != week.key else { return }
                let content = UNMutableNotificationContent()
                content.sound = .default
                content.title = "TempoLens weekly insights"
                let apps = summary.apps.prefix(3).map { $0.name + " " + WeeklyDelivery.duration($0.seconds) }.joined(separator: ", ")
                let sites = summary.sites.prefix(3).map { $0.name + " " + WeeklyDelivery.duration($0.seconds) }.joined(separator: ", ")
                content.body = "\(WeeklyDelivery.duration(summary.total)) foreground · Apps: \(apps.isEmpty ? "None" : apps) · Sites: \(sites.isEmpty ? "None" : sites)"
                content.userInfo = ["week": week.key]
                let request = UNNotificationRequest(identifier: "weekly-" + week.key, content: content, trigger: nil)
                // Reserve the week before submitting to prevent overlapping checks.
                defaults.set(week.key, forKey: "weeklyLast")
                center.add(request) { error in
                    if error != nil {
                        DispatchQueue.main.async {
                            if defaults.string(forKey: "weeklyLast") == week.key { defaults.removeObject(forKey: "weeklyLast") }
                        }
                    }
                }
            }
        }
    }
}
extension Notification.Name {
    static let weeklySettingsChanged = Notification.Name("TempoLens.weeklySettingsChanged")
}
