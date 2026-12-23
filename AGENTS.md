# TempoLens development guide

## Project overview

TempoLens is a local activity tracker for Windows, macOS and Ubuntu GNOME. It records app and website time, displays daily and weekly reports, and synchronizes devices over a trusted network. Start with README.md, docs/development.md, docs/browsers.md, docs/sync.md and the platform READMEs under apps/.

## Source map

- apps/macos/Sources/App.swift manages the dashboard and menu bar tracker lifecycle.
- Tracker.swift observes running apps, focus, idle and session state, processes browser reports, inventories installed apps, and persists history. Host.swift handles browser native messages.
- Views.swift contains SwiftUI screens and controls. Design.swift defines adaptive colors, panels, motion, gradients and button styles.
- Sync.swift, SyncHost.swift and SyncDelta.swift handle pairing, hosting and incremental exchange. DeltaStore.swift handles persistent sync storage.
- WeeklyInsights.swift and WeeklyAggregation.swift implement weekly reports and notifications.
- apps/ubuntu/app.py contains the GTK 4 and libadwaita dashboard. tracker.py handles tracking and persistence. The gnome-extension directory supplies GNOME Shell activity and panel integration, including Wayland.
- Ubuntu grouping.py, browser_activity.py and weekly.py handle reporting. sync.py, sync_client.py and sync_delta.py implement synchronization. native-host.py receives extension messages.
- shared/browser-extension contains the shared Manifest V3 worker and popup. shared/package_browser.py packages browser releases. Store assets live under store/.
- tests/ contains synthetic Python, Swift and browser tests.
- apps/windows/app.py owns the PySide6 dashboard, tray, focus hook, notifications, settings and device sync. controls.py implements the ambient canvas, switches, pickers, segmented controls and hourly chart. tracker.py samples Win32 windows and idle time without reading window titles. native-host.py handles browser reports. build_icon.py and install.ps1 package the desktop app and bridge.
- Windows and Ubuntu share apps/ubuntu/activity_core.py for timing, browser reports, history and snapshots, plus grouping.py, weekly.py, browser_activity.py, extension_ids.py and the sync modules. Keep these imports independent of GTK and test changes on both platforms.

## Build and install

On macOS 14 or later, install Xcode Command Line Tools. Run from the repository root.

    ./apps/macos/scripts/build.sh
    open apps/macos/build/TempoLens.app

The build script compiles Swift sources, creates the icon, bundles the extension and Python sync resources, and ad hoc signs the app. Mac hosting needs Python 3 and OpenSSL. Use apps/macos/Update TempoLens.command for local installation. Stop the running tracker and back up Application Support/TempoLens before replacement. Keep the bundle identifier stable. Preserve history and credentials.

On Ubuntu GNOME, follow apps/ubuntu/README.md. From apps/ubuntu install the dependencies with apt, then run ./install.sh. The installer registers the desktop launcher, native hosts and GNOME extension. A new GNOME login may be needed to load the bridge. Use repair-browser.py for Snap Brave setup as documented. Ubuntu visual and integration checks require a real GNOME session.

### Windows

Use x64 Python 3.12 and PowerShell from the repository root. See apps/windows/README.md. Install dependencies with `py -3 -m pip install psutil PySide6-Essentials pyinstaller`. Build with `./apps/windows/install.ps1 -BuildOnly`. Choose Stop Tracker in the tray before running `./apps/windows/install.ps1 -InstallBuilt`. Closing the dashboard leaves tracking active. Never run a second tracker against the same data.

Keep %LOCALAPPDATA%\Programs\TempoLens separate from %LOCALAPPDATA%\TempoLens, which holds history, device identity, sync stores and secrets. Preserve both the user data and HKCU browser host registrations during upgrades. Chrome, Brave and Firefox use com.tempolens.host and Bridge.exe. Hosting needs OpenSSL. Focus changes trigger checks, with reconciliation every 5 seconds on power or 15 seconds on battery.

Run `py -3 -m unittest discover -s tests -v` with OpenSSL on PATH. tests/test_windows.py and tests/test_windows_dashboard.py use temporary storage. Check Today, Weekly insights, History, Applications, Browsers, Device sync and Settings in both themes. Verify reduced motion, long rankings, browser close/reopen, tray exit, lock and resume, and pairing with the other platforms. Keep release binaries out of Git. The PyInstaller dashboard requires its entire output directory.

Run `./apps/windows/package.ps1` to produce the unsigned x64 TempoLens-Setup.exe and its SHA-256 checksum in apps/windows/build/release. setup.py installs the desktop directory, browser bridge and Start menu shortcut without requiring Python on the user's PC. Keep setup.py and install.ps1 registrations aligned. Verify the installer on a clean Windows account before distribution.

## Tracking and data

History uses hourly buckets with local day, hour, kind, identifier, name, system flag, and foreground and background seconds. Foreground stops after the idle threshold. Background includes running apps and open domains while the session is awake and unlocked. Background entries can overlap. Website time is already included in browser time, so never add it again to app totals. Keep visit counts separate from duration. Handle sleep, lock, pause, restart and clock changes.

Keep raw buckets and group at display time. Merge matching apps and domains across devices using existing alias rules. Preserve browser and profile identity when splitting. Tracking display preferences are local to the viewing device. Mixed means grouped entries have different preferences. Show a device breakdown on hover and apply explicit selections to the grouped entries.

## Browser integration

The extension sends domain snapshots through native messaging. Use browser events and periodic heartbeats to reconcile state. Keep profile IDs distinct and exclude private windows. Handle missing hosts, stale reports and browser restarts. Cache icons and transmit changes when needed. Never collect full URLs or page titles. Follow docs/browsers.md for store IDs, permissions and native host registration.

## Sync and privacy

Either platform can host or join. Pair over a trusted LAN, Tailscale or a supported VPN. Preserve the pinned certificate fingerprint and bearer token checks. Store credentials in platform private storage. Use incremental compressed transfers and cached icons. Reconcile snapshots when hosts change and preserve local history on disconnect. Review sync changes on both platforms and with older clients where supported.

Never commit real history, pairing codes, tokens, browser profiles, private keys or identifying logs. Use synthetic fixtures. Avoid deleting user data during installation or debugging.

## UI conventions

Use the existing SwiftUI components and Ink colors on Mac. On Ubuntu use GTK 4, libadwaita and the existing CSS classes in app.py. Maintain light, dark and system appearance. Prefer readable contrast, muted action buttons, consistent spacing, rounded panels and familiar icons.

Keep animations smooth and respect reduced motion. Limit background animation to active windows and conserve power. Use the existing in-app tooltip style for explanatory text. Keep tooltip positions inside the window and support accessibility labels. Limit large rankings with Show more and preserve device grouping.

## Performance

Use workspace or GNOME events for focus changes and periodic reconciliation for missed events. Mac routine checks run every 5 seconds on power and 15 seconds on battery. Save changed history on a schedule. Avoid refreshing hidden dashboards or rebuilding large lists on animation frames. Cache icons and reuse stored sync data. Batch work where possible and keep expensive work off the UI thread.

## Continuing work

Inspect git status before editing. Start from the latest main in a branch or separate worktree. Preserve existing local changes. Make corresponding changes on both platforms when behavior is shared. Review protocol changes in both clients and hosts. Keep build scripts and setup documentation aligned.

The repository documents checks in README.md. Python tests use unittest discovery from tests/. Swift checks are standalone programs under tests/. Browser worker checks use Node. Use synthetic data and run relevant checks when requested. For desktop work, inspect actual light and dark screens, hover states and tracking after installation when the environment permits.

Open a focused pull request for shared changes. Record the platform, reproduction steps and limitations for issues. Keep generated builds and private data outside version control.
