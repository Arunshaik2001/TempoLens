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

Open TempoLens → Browsers → Open extension folder. In Brave open brave://extensions or in Chrome open chrome://extensions. Enable Developer mode, choose Load unpacked, and select the browser-extension folder shown by TempoLens. Open the extension popup and select the correct browser name if needed. Private windows are excluded.

If a site icon is missing, open its tab, then open the TempoLens browser popup and choose **Improve icons for open tabs**. The browser may ask for access to the icon servers used by the currently open tabs. This is optional. TempoLens also uses the browser's local favicon cache without this permission. Icons for sites no longer open can be recovered when you revisit them. No external icon service is used.

These instructions target normal Brave and Chrome installations. For Snap Brave, start Brave once, then run `/usr/bin/python3 repair-browser.py` after each install or update. Reload the extension. The separate host uses ~/snap/brave/common/tempolens and keeps Snap confinement enabled.

## Sync with Mac

TempoLens offers three sync modes in Device sync. Ubuntu hosts the encrypted sync server, and the Mac connects to it. Only one server mode runs at a time.

### Local Network

1. Connect both devices to the same reachable, trusted LAN.
2. On Ubuntu, select Local Network, verify the Ubuntu address, and enable the sync server.
3. Copy the pairing code. On Mac, open Settings → Device sync, select Local Network, and paste the code.

### Tailscale

1. Install Tailscale on both devices and sign into the same tailnet. See https://tailscale.com/docs/how-to/quickstart.
2. On Ubuntu, select Tailscale in Device sync. Refresh status if needed, then enable the server.
3. Copy the pairing code. On Mac, select Tailscale in Settings → Device sync and paste the code.
4. Keep Tailscale connected on both devices. The Mac can then sync across different networks.

Tailscale mode uses the Ubuntu device's Tailscale IPv4 address and binds the server to that address. Allow TCP port 47832 from the Mac through the Ubuntu firewall and tailnet access rules if needed. The current implementation supports Tailscale's default IPv4 range. Switching modes on Ubuntu restarts the server on the selected network. Mac saves a separate pairing for each mode.

### Custom VPN

1. Connect both devices to a VPN that permits device-to-device traffic.
2. On Ubuntu, choose Custom VPN. Enter Ubuntu's VPN IPv4 address and the Mac's VPN IPv4 address, then save and enable the server.
3. Copy the pairing code privately. On Mac, select Custom VPN in Settings → Device sync and pair.
4. Permit TCP port 47832 from the Mac's VPN address in the Ubuntu firewall if needed.

Custom VPN binds to the entered Ubuntu address and accepts only the specified Mac source address, in addition to TLS certificate pinning and the pairing token. It supports RFC 1918 and shared-range IPv4 addresses. If the VPN changes addresses, update the settings and replace the pairing. VPNs that block peer traffic or translate the source address may require different VPN configuration. TempoLens cannot bypass those restrictions.

The pairing code contains a secret. Transfer it privately. Sync uses TLS with a pinned certificate fingerprint and a random bearer token. Reset pairing code on Ubuntu to revoke codes for all modes, then pair again. Forget removes a stored device snapshot; a still paired Mac uploads it again on its next sync.

The paired Mac syncs on startup and approximately every 60 seconds on power or 120 seconds on battery while both trackers are running. It retains the last received snapshot when offline and retries when reachable. Enable Start TempoLens at login on both devices for automatic recovery after a restart and login. Ubuntu must have its sync server enabled. VPN connections and the network must be available. Activity remains on your devices. Data includes app identifiers, website domains, hourly foreground and background totals, and cached icons. Browser URLs and page titles are not included. Mac pairing credentials are stored in Keychain. Ubuntu data is stored under ~/.local/share/tempolens.

## Timing and limitations

Foreground time stops after the idle threshold. Background time includes running apps and open website domains while the session is awake and unlocked. Report totals count overlapping intervals once across apps and devices. Both counts the union of foreground and background intervals, which can overlap across apps. Rankings show individual app or domain time and may overlap. Website time is already included in browser app time. Older hourly history lacks intervals, so its totals are estimates. Each device uses its local calendar and hour.

The GNOME bridge reports application and focus changes as events. Routine reconciliation runs every 5 seconds on external power and 15 seconds on battery. Older bridges fall back to 2-second checks until the updated extension is loaded. Inbox changes trigger checks immediately. History is saved every 30 seconds on power or 60 seconds on battery when changed. The hidden dashboard does not refresh. Some apps without GNOME windows may not appear in the running app list. If the bridge is unavailable, app tracking pauses. Browser tab state updates on browser events and a roughly one minute heartbeat. Browser and Ubuntu integration still need validation on an Ubuntu desktop.

## Appearance and motion

The dashboard uses GTK 4 and libadwaita with light, dark and system themes. Switches, navigation and report changes use eased 460 ms transitions. GTK's system animation setting is respected. The browser popup also respects reduced-motion preferences.
