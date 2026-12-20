# Development guide

## Add a platform

1. Put platform-specific sources and build instructions in `apps/<platform>/`. Keep installers independent. Reuse the shared extension where native messaging is available.
2. Use a persistent per-install UUID. Collect local activity into hourly buckets with day, hour, kind (app or site), id, name, system, foreground and background. Times are seconds. New buckets also carry optional Unix-time spans with start, end and foreground fields. Coalesce adjacent spans of the same state. Reports union intervals across apps and devices, and mark legacy hourly totals as estimates. Use stable app identifiers and lowercase hostnames. Exclude private browsing, page titles and URLs.
3. Follow the paired TLS exchange in [Sync.swift](../apps/macos/Sources/Sync.swift) and [sync.py](../apps/ubuntu/sync.py). POST /sync with the paired bearer token and a device object containing id, platform, name, buckets and optional icons. Verify the paired certificate fingerprint. Keep secrets in platform storage outside this checkout.
4. Supply base64 PNG icons keyed by app:<identifier> or website domain. Cache by SHA-256 of the lowercase key. Each image can be up to 16 KiB. The current exchange handles up to 300 icons. Keep original buckets separate and group at display time.
5. Add matching tests, a platform build check and a pairing smoke test. Validate both directions against the current desktop clients before changing the protocol.

## Work to pick up

- **macOS build and sync** — Build on a Mac, pair with Ubuntu, and check that a Mac-only application with an available icon appears on Ubuntu after sync. Check the previous build still pairs. Test a missing helper icon and the icon count limit.
- **Cross-device grouping** — Compare Brave, ChatGPT, www and non-www domains with merging on and off. Confirm identical sums in both modes. Add stable aliases for ambiguous app names and test same-name collisions. Verify timing preferences for identical IDs.
- **GNOME** — Validate the panel after a new login. Check temporary window IDs, system visibility, and focus after idle or suspend.
- **Browser** — Test standard Chrome, Brave and Snap Brave after an update. Check Connected, pause, browser restart and an absent tracker. The Snap bridge uses the user's Snap common directory.

Create an issue with platform, build commit, reproduction steps, expected result and actual result. Use a branch per issue. Keep test data synthetic.
