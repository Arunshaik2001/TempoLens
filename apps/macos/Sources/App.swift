import SwiftUI
import AppKit
import UserNotifications

final class TempoLensDelegate: NSObject, NSApplicationDelegate, UNUserNotificationCenterDelegate {
    func applicationDidFinishLaunching(_ notification: Notification) {
        UNUserNotificationCenter.current().delegate = self
        DispatchQueue.main.async { NotificationSetup.firstLaunch() }
    }
    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification,
                                withCompletionHandler completion: @escaping (UNNotificationPresentationOptions) -> Void) {
        completion([.banner, .sound])
    }
    func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse,
                                withCompletionHandler completion: @escaping () -> Void) {
        if let week = response.notification.request.content.userInfo["week"] as? String {
            DispatchQueue.main.async {
                self.showDashboard()
                WeeklyRoute.shared.weekKey = week
            }
        }
        completion()
    }
    private var stopping = false

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if stopping { return .terminateNow }
        closeDashboard()
        return .terminateCancel
    }

    func closeDashboard() {
        for window in NSApp.windows where window.canBecomeMain {
            window.close()
        }
        DispatchQueue.main.async {
            NSApp.setActivationPolicy(.accessory)
        }
    }

    func showDashboard() {
        NSApp.setActivationPolicy(.regular)
        NSApp.activate(ignoringOtherApps: true)
    }

    func stopTracker() {
        stopping = true
        NSApp.terminate(nil)
    }
}

struct TrackerMenu: View {
    @EnvironmentObject var tracker: Tracker
    @Environment(\.openWindow) private var openWindow
    let delegate: TempoLensDelegate

    var body: some View {
        Text(tracker.state.paused ? "Tracking paused" : "Tracking enabled")
        Button("Open Dashboard") {
            delegate.showDashboard()
            openWindow(id: "dashboard")
        }
        Divider()
        Button(tracker.state.paused ? "Resume Tracking" : "Pause Tracking") {
            tracker.update { $0.paused.toggle() }
        }
        Button("Stop Tracker") {
            delegate.stopTracker()
        }
    }
}

@main
struct TempoLensApp: App {
    @NSApplicationDelegateAdaptor(TempoLensDelegate.self) private var delegate
    @StateObject private var tracker = Tracker()
    @Environment(\.openWindow) private var openWindow

    var body: some Scene {
        Window("TempoLens", id: "dashboard") {
            Shell().environmentObject(tracker)
        }
        .windowStyle(.hiddenTitleBar)
        .defaultSize(width: 1060, height: 740)

        MenuBarExtra("TempoLens", systemImage: "waveform") {
            TrackerMenu(delegate: delegate).environmentObject(tracker)
                .onReceive(WeeklyRoute.shared.$weekKey.compactMap { $0 }) { _ in
                    delegate.showDashboard()
                    openWindow(id: "dashboard")
                }
        }
    }
}
