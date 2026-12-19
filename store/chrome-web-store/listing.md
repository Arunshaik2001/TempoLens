# Chrome Web Store listing

## Name
TempoLens

## Short description
Track website time locally with TempoLens, your desktop activity tracker for macOS and Ubuntu.

## Detailed description
TempoLens is a browser companion for the TempoLens desktop activity tracker on macOS and Ubuntu.

See the current website, open-tab counts and connection status from the browser popup. Send website domains and tab activity to the local TempoLens app so it can include website time in your activity reports. Pause browser tracking whenever you need a break.

The desktop app is required. Install and open TempoLens, then install this extension in Chrome or Brave. If the extension shows disconnected, check the desktop app’s browser setup.

Incognito tabs are excluded. Website time is part of browser time in desktop reports. The extension does not track browsing on devices where it is not installed.

## Category
Productivity

## Single purpose
Provide website activity to the local TempoLens desktop tracker and display browser tracking status and controls.

## Permission justifications
- tabs — Read tab URLs and active states to identify website domains and measure website activity. Only HTTP and HTTPS domains are included in native snapshots. Incognito tabs are excluded.
- storage — Save local connection status, tracking preferences and cached website icons.
- alarms — Periodically refresh the local tracker’s tab snapshot while the browser is running.
- nativeMessaging — Send domain and tab activity snapshots to the installed TempoLens native host.
- favicon — Retrieve website icons from the browser’s favicon cache.
- Optional HTTP/HTTPS host permissions — Requested when the user chooses “Improve icons for open tabs” for the icon origins of open tabs. They allow fetching those icons directly when available. The core tracking feature works without granting them.

## Privacy practices form
Review the current dashboard wording and declare website activity and any other applicable data types accurately. Browsing activity is used for the prominently described tracking feature. Tab URLs are read locally to extract domains. Full page URLs are not included in native snapshots. Optional icon requests contact the relevant icon servers. The desktop app can sync data to a user-paired device when enabled.

Use the hosted public URL of privacy-policy.md after publishing it in the repository. Confirm the policy and disclosures match the version you submit.

## Assets
- images/01-browser-companion.png — 1280 × 800
- images/02-pause-tracking.png — 1280 × 800
- images/small-promo-440x280.png — optional promotional tile
- Extension icon is included in the ZIP.

Screenshots use the actual popup UI with illustrative local demo state.
