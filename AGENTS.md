# TempoLens development guide

## Project overview

TempoLens is a local activity tracker for macOS and Ubuntu GNOME. It records app and website time, displays daily and weekly reports, and synchronizes devices over a trusted network. Start with README.md, docs/development.md, docs/browsers.md, docs/sync.md and apps/ubuntu/README.md for user setup and protocol details.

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

## Build and install

On macOS 14 or later, install Xcode Command Line Tools. Run from the repository root.

    ./apps/macos/scripts/build.sh
    open apps/macos/build/TempoLens.app

The build script compiles Swift sources, creates the icon, bundles the extension and Python sync resources, and ad hoc signs the app. Mac hosting needs Python 3 and OpenSSL. Use apps/macos/Update TempoLens.command for local installation. Stop the running tracker and back up Application Support/TempoLens before replacement. Keep the bundle identifier stable. Preserve history and credentials.

On Ubuntu GNOME, follow apps/ubuntu/README.md. From apps/ubuntu install the dependencies with apt, then run ./install.sh. The installer registers the desktop launcher, native hosts and GNOME extension. A new GNOME login may be needed to load the bridge. Use repair-browser.py for Snap Brave setup as documented. Ubuntu visual and integration checks require a real GNOME session.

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
