# Browser activity

Install the companion in **each profile** you want to track. In Browsers, check the connection and profile count. The 0.2.0 companion stores a random ID in each profile's local extension storage. Old companions share one legacy slot per browser. Clearing local extension storage generates a new ID. A closed or disconnected profile can stay visible until its last heartbeat expires (five minutes on macOS, two and a half minutes on Ubuntu). Pausing one profile stops its website reporting independently.

**Merge websites across browsers** defaults to on in Today, History, Weekly insights and Applications. Each device remembers its own preference. For a domain open in two browsers for ten minutes, merged time is ten minutes. With merging off, each browser shows its own ten minutes. Foreground takes precedence in merged time. Tabs and profiles of the same browser share a domain row. Profiles are tracked independently but their IDs and names are absent from history. The device merge switch works separately, and domain timing preferences still apply across browsers. Website time never increases the app total.

Older records appear under **Unknown browser** in split mode. Update both desktop apps for browser attribution over sync. New records keep the original domain total plus optional per-browser foreground and background durations in browserTimes. No profile identifiers are needed for sync.

## Brave and Chrome

Use the Chrome Web Store link in Browsers. Multiple profiles require the 0.2.0 update in every profile. The public listing changes only after store submission and approval. From the repository root, build the upload with:

    python3 store/chrome-web-store/package.py

## Firefox

The desktop installers include a test ZIP. On Firefox 140 or later, open about:debugging, choose This Firefox, then Load Temporary Add-on and select TempoLens-firefox.zip from the package shown in Browsers. Repeat after restarting Firefox. For permanent installation submit the ZIP for Mozilla signing. The native host is registered for tempolens@tempolens.local. Sandboxed Linux packages require a working native messaging portal. If the browser does not expose one, use a native Firefox installation. To rebuild:

    python3 shared/package_browser.py firefox build/TempoLens-firefox.zip

## Safari on macOS

Safari uses a bundled Web Extension and a shared app-group inbox. The ordinary ad hoc build does not enable Safari. Use a signing identity and provisioning profiles for com.tempolens.mac and com.tempolens.mac.Safari with the same macOS app group. Set SAFARI_IDENTITY, SAFARI_GROUP, SAFARI_APP_PROFILE and SAFARI_EXTENSION_PROFILE in the build environment. Run from the repository root:

    zsh apps/macos/scripts/build.sh
    zsh apps/macos/scripts/safari.sh apps/macos/build/TempoLens.app

Install the signed build, launch it and use Browsers → Open Safari Extensions to enable TempoLens in each Safari profile. Grant website access for the sites to track. Safari can only report tabs whose URLs it exposes to the extension. Private tabs are filtered. Verify the signed build in Safari before distribution. Ubuntu can display Safari activity synced from a Mac.
