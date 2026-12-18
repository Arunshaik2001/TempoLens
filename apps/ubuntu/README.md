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

Launch TempoLens from the application menu. In Settings, the GNOME activity bridge should show Connected. Tracking continues when you close the dashboard. The GNOME top panel shows a system monitor icon with Open Dashboard, Pause / Resume Tracking and Stop Tracker. Stop Tracker exits the app and hides the icon. After updating the GNOME bridge, log out and back in to load the new panel indicator. Start the app again after logging in.

## Browser extension

Open TempoLens → Browsers → Open extension folder. In Brave open brave://extensions or in Chrome open chrome://extensions. Enable Developer mode, choose Load unpacked, and select the browser-extension folder shown by TempoLens. Open the extension popup and select the correct browser name if needed. Private windows are excluded.

If a site icon is missing, open its tab, then open the TempoLens browser popup and choose **Improve icons for open tabs**. The browser may ask for access to the icon servers used by the currently open tabs. This is optional. TempoLens also uses the browser's local favicon cache without this permission. Icons for sites no longer open can be recovered when you revisit them. No external icon service is used.

These instructions target normal Brave and Chrome installations. For Snap Brave, start Brave once, then run `/usr/bin/python3 repair-browser.py` after each install or update. Reload the extension. The separate host uses ~/snap/brave/common/tempolens and keeps Snap confinement enabled.

## Sync with Mac

1. Put the Ubuntu PC and Mac on the same trusted local network.
2. On Ubuntu open Device sync. Check the network address and save it if needed. Turn on Local sync server.
3. Choose Copy pairing code. Transfer the code privately to the Mac.
4. Install TempoLens 0.2.0 on the Mac, put it in /Applications, and open it. In Settings paste the code and choose Pair device. Allow local network access if macOS asks.
5. The Mac syncs immediately and about every 30 seconds while both apps are running. Today and History offer All devices and individual device views. The Ubuntu dashboard receives the Mac snapshot when the Mac syncs.

Ubuntu listens on TCP port 47832. If a firewall blocks the connection, allow that port from the Mac's LAN address in your firewall. The server uses TLS with a certificate fingerprint pinned by the pairing code and a random bearer token. The code grants access to the shared activity data, so keep it private. Reset pairing code on Ubuntu to revoke existing codes and pair again. Forget removes a stored device snapshot; a still paired Mac will upload it again on its next sync.

Ubuntu is the sync server. When it is offline, the Mac keeps its last received snapshot and retries when it can reach Ubuntu again. There is no cloud service. Data includes app identifiers, website domains, hourly foreground and background totals, and cached website icons. Browser URLs and page titles are not included. Pairing credentials on the Mac are stored in Keychain. Ubuntu data and credentials are stored under ~/.local/share/tempolens.

## Timing and limitations

Foreground time stops after the idle threshold. Background time includes running apps and open website domains while the session is awake and unlocked. Time can overlap across devices and background items. Combined foreground totals represent the sum of device time. Website time is already included in browser app time. Each device uses its local calendar and hour.

The GNOME bridge exposes application IDs and focus, and the tracker samples every two seconds. Some apps without GNOME windows may not appear in the running app list. If the bridge is unavailable, app tracking pauses. Browser tab state updates on browser events and a roughly one minute heartbeat. Browser and Ubuntu integration still need validation on an Ubuntu desktop.

## Appearance and motion

The dashboard uses GTK 4 and libadwaita with light, dark and system themes. Switches, navigation and report changes use eased 460 ms transitions. GTK's system animation setting is respected. The browser popup also respects reduced-motion preferences.
