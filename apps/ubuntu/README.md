# TempoLens for Ubuntu

Targets Ubuntu Desktop with GNOME Shell 46–50, including Wayland. The dashboard uses GTK 4 and libadwaita. The activity bridge is a GNOME Shell extension because Wayland limits access to other windows. KDE and other desktops are not supported by this version.

## Install

From the repository root, run `cd apps/ubuntu`, and install the free system dependencies.

    sudo apt update
    sudo apt install python3-gi python3-gi-cairo python3-cairo gir1.2-gtk-4.0 gir1.2-adw-1 openssl
    ./install.sh

The installer puts the app under ~/.local/share/tempolens/app, adds a desktop launcher, and registers the browser host for Brave and Google Chrome. It preserves existing activity data.

If the GNOME bridge cannot be enabled immediately, log out and back in, then run

    gnome-extensions enable activity@tempolens.local

Launch TempoLens from the application menu. In Settings, enable **Start TempoLens at login** to start tracking in the background after your next desktop login. This option is off until enabled. In Settings, the GNOME activity bridge should show Connected. Tracking continues when you close the dashboard. The GNOME top panel shows a system monitor icon with Open Dashboard, Pause / Resume Tracking and Stop Tracker. Stop Tracker exits the app and hides the icon. After updating the GNOME bridge, log out and back in to load the new panel indicator. Start the app again after logging in.

## Browser extension

See [browser and profile setup](../../docs/browsers.md) for Firefox, multiple profiles and the browser merge toggle.

In TempoLens → Browsers, choose Open Chrome Web Store for Brave or Chrome. Add TempoLens and confirm the installation. Check the extension popup for the connection status. Private windows are excluded.

If a site icon is missing, open its tab, then open the TempoLens browser popup and choose **Improve icons for open tabs**. The browser may ask for access to the icon servers used by the currently open tabs. This is optional. TempoLens also uses the browser's local favicon cache without this permission. Icons for sites no longer open can be recovered when you revisit them. No external icon service is used.

These instructions target normal Brave and Chrome installations. For Snap Brave, start Brave once, then run `/usr/bin/python3 repair-browser.py` after each install or update. Reload the extension. The separate host uses ~/snap/brave/common/tempolens and keeps Snap confinement enabled.

## Sync with Mac

Either computer can host. Open **Device sync** on Ubuntu and **Settings → Device sync** on Mac. If your current pairing works, keep it. Both directions exchange activity and icons incrementally.

1. On the computer that stays online, select **Generate pairing code**. Pick a network below, check the address and enable the sync server. Copy the pairing code privately.
2. On the other computer, select **Enter pairing code**, choose the same network, paste the code and select **Pair device**. Check the last sync time on both devices.
3. To switch roles, update both devices first. Stop hosting on the old server. On the old client choose **Disconnect and keep history**. Both dashboards retain the last synced history. Enable hosting on that client, copy the new code and enter it on the other device.

During a host change the devices compare content fingerprints. Matching records, icons and inventories are reused from local storage. Changes and missing records are sent over pinned TLS. Deleted records are omitted from the rebuilt snapshot. The next sync uses ordinary incremental updates. An older server code or an empty cache may require a full first transfer. Only pair devices you trust. Disconnecting preserves history and does not revoke access on the host.

### Network options

- **Local Network** requires a trusted LAN and a reachable private IPv4 address. On Mac, leave the address blank for automatic detection or enter the correct address if multiple interfaces are active.
- **Tailscale** requires both devices on the same tailnet. Keep Tailscale connected. The server binds to its Tailscale IPv4 address. On Mac, enter that address manually if automatic detection selects the wrong interface.
- **Custom VPN** requires a VPN that permits device-to-device traffic. Enter both VPN IPv4 addresses on the server. It accepts only the specified client address. Use private or shared-range IPv4 addresses and replace the pairing if the server address changes.

Permit TCP port 47832 from the client to the host in the relevant firewall or network rules. Keep TempoLens running on both devices. Mac hosting uses the Python 3 supplied by Xcode Command Line Tools and the bundled server scripts. Ubuntu clients sync about once per minute. Mac clients sync about every minute on power and every two minutes on battery.

### Privacy

The code contains a secret. Sync uses TLS with a pinned certificate fingerprint and a bearer token. Reset the code on the host to revoke access for all clients, then pair again. Forgetting a snapshot or stopping the server does not revoke a code. Connected clients can receive other devices’ activity from the same server. Only pair trusted devices.

Sync includes app identifiers, website domains, hourly activity, app inventory and cached icons. Browser URLs and page titles are excluded. Mac client credentials are stored in Keychain. Server credentials and Ubuntu client credentials are stored in private files in each app’s data directory.

## Timing and limitations

Foreground time stops after the idle threshold. Background time includes running apps and open website domains while the session is awake and unlocked. Time can overlap across devices and background items. Combined foreground totals represent the sum of device time. Website time is already included in browser app time. Each device uses its local calendar and hour.

The GNOME bridge reports application and focus changes as events. Routine reconciliation runs every 5 seconds on external power and 15 seconds on battery. Older bridges fall back to 2-second checks until the updated extension is loaded. Inbox changes trigger checks immediately. History is saved every 30 seconds on power or 60 seconds on battery when changed. The hidden dashboard does not refresh. Some apps without GNOME windows may not appear in the running app list. If the bridge is unavailable, app tracking pauses. Browser tab state updates on browser events and a roughly one minute heartbeat. Browser and Ubuntu integration still need validation on an Ubuntu desktop.

## Appearance and motion

The dashboard uses GTK 4 and libadwaita with light, dark and system themes. Switches, navigation and report changes use eased 460 ms transitions. GTK's system animation setting is respected. The browser popup also respects reduced-motion preferences.
