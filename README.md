# TempoLens

TempoLens records foreground and background activity on Ubuntu GNOME, macOS and [Windows](apps/windows/README.md). See [browser and profile setup](docs/browsers.md) for Brave, Chrome and Firefox.

## Start on another computer

```sh
git clone https://github.com/Arunshaik2001/TempoLens.git
cd TempoLens
git switch -c fix/short-description
```

For an existing clean checkout, run `git switch main` and `git pull --ff-only` before starting your branch. Commit on the branch and open a pull request against main.

| Directory | Purpose |
| --- | --- |
| [apps/macos](apps/macos) | SwiftUI dashboard, tracker, sync client and server, and native messaging host |
| [apps/ubuntu](apps/ubuntu) | GTK dashboard, GNOME bridge, Python host, sync client and server |
| [apps/windows](apps/windows/README.md) | Qt dashboard, Windows tracker, browser bridge and device sync |
| [shared/browser-extension](shared/browser-extension) | Manifest V3 extension shared across platforms |
| [tests](tests) | Synthetic activity and native messaging checks |
| [docs](docs/development.md) | Device integration, debugging and open work |

### Ubuntu

Follow the [Ubuntu setup guide](apps/ubuntu/README.md). Run the installer from a full checkout so it can copy the shared extension. Run the browser repair script after installation for Snap Brave. Never commit your live profile or pairing data.

### macOS

Use macOS 14 or later with Xcode Command Line Tools. From the repository root run the following commands for a development build.

```sh
./apps/macos/scripts/build.sh
open apps/macos/build/TempoLens.app
```

Stop the old tracker first. For a local installation run `bash "apps/macos/Update TempoLens.command"`. This builds and ad hoc signs the app and backs up the previous copy when present. In TempoLens → Browsers, choose Open Chrome Web Store for Brave or Chrome, or Open Firefox Add-ons for Firefox. Add TempoLens and confirm the installation. Check the extension popup for the connection status. Private windows are excluded.

### Sync and reports

Either Ubuntu or Mac can host. Open **Device sync** (under Settings on Mac). Choose **Generate pairing code** on the device that stays online, select a network, enable the server and copy the code privately. Choose **Enter pairing code** on the other device, select the same network and pair. See [sync setup](apps/ubuntu/README.md#sync-with-mac) for network settings and role changes.

The Mac build packages the same Python sync server as Ubuntu. Build from the full checkout with the Xcode Command Line Tools installed. Hosting uses `/usr/bin/python3` and OpenSSL on the Mac.

Choose All devices and toggle **Merge matching apps and websites**. Matching uses app display names with common aliases, or hostnames ignoring case and the www prefix. Other subdomains stay separate. Times are additive even when devices overlap. Website time is already included in browser time.

### Checks

```sh
python3 -m unittest discover -s tests -v
python3 -m compileall -q apps/ubuntu
node --check shared/browser-extension/worker.js
node --check shared/browser-extension/popup.js
```

Use synthetic examples for debugging and issue reports. Remove browser domains, pairing codes, machine identifiers and private paths from logs.
