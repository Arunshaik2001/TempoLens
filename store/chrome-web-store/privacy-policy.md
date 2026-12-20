# TempoLens privacy policy

This policy covers the TempoLens browser extension and its connection to the TempoLens desktop app on macOS and Ubuntu.

## Data used

The extension reads open tabs’ URLs and active states to identify HTTP and HTTPS website domains and which tab is selected. Incognito tabs are excluded. It sends domain names, tab identifiers, selected states, browser name, a random profile identifier stored locally, and tracking status to the locally installed TempoLens native messaging host. Full page URLs are not sent in these snapshots.

The extension stores local preferences, connection status, website lists and cached icons in browser storage. Icons may be included in snapshots to help the desktop app identify websites.

## Website icons

TempoLens first uses the browser’s favicon cache. If you choose “Improve icons for open tabs,” the browser may ask for access to the icon origins of open tabs. When granted, the extension may request icons directly from those servers. These requests omit credentials and referrers. Icon servers can still receive normal network information such as your IP address. You can decline this optional access and continue using tracking.

## Desktop storage and syncing

The desktop app stores activity history locally, including domain totals by browser. The profile identifier distinguishes live snapshots and is excluded from synced history. If you enable device sync and pair another device, the desktop app can transfer activity data to that device over the configured network connection. Sync is controlled in the desktop app. Browser tracking can be paused from the extension popup.

## Sharing and use

TempoLens uses browsing activity to provide the user-facing activity tracking feature. The extension does not sell browsing data or use it for advertising. It does not send browsing activity to an analytics service. Data is passed to the local native host and, when enabled, may be synced to a paired device as described above.

TempoLens’s use and transfer of information received from Google APIs will adhere to the Chrome Web Store User Data Policy, including the Limited Use requirements.

## Controls and deletion

Pause tracking in the extension popup or remove the extension in browser settings. Browser storage can be removed by uninstalling the extension. Removing the extension does not delete existing desktop history. Manage or delete that history separately on each device.

## Contact

For privacy questions, open an issue in the TempoLens repository at https://github.com/Arunshaik2001/TempoLens/issues. Avoid including private browsing history in public issues.
