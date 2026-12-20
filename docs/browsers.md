# Browser activity

Install the companion in **each profile** you want to track. In Browsers, check the connection and profile count. The 0.2.0 companion stores a random ID in each profile's local extension storage. Old companions share one legacy slot per browser. Clearing local extension storage generates a new ID. A closed or disconnected profile can stay visible until its last heartbeat expires (five minutes on macOS, two and a half minutes on Ubuntu). Pausing one profile stops its website reporting independently.

**Merge websites across browsers** defaults to on in Today, History, Weekly insights and Applications. Each device remembers its own preference. For a domain open in two browsers for ten minutes, merged time is ten minutes. With merging off, each browser shows its own ten minutes. Foreground takes precedence in merged time. Tabs and profiles of the same browser share a domain row. Profiles are tracked independently but their IDs and names are absent from history. The device merge switch works separately, and domain timing preferences still apply across browsers. Website time never increases the app total.

Older records appear under **Unknown browser** in split mode. Update both desktop apps for browser attribution over sync. New records keep the original domain total plus optional per-browser foreground and background durations in browserTimes. No profile identifiers are needed for sync.

## Brave and Chrome

Use the Chrome Web Store link in Browsers. Multiple profiles require the 0.2.0 update in every profile. The public listing changes only after store submission and approval. From the repository root, build the upload with:

    python3 store/chrome-web-store/package.py

## Firefox

In Browsers, select **Open Firefox Add-ons** and install [TempoLens](https://addons.mozilla.org/firefox/addon/tempolens/) in each Firefox profile. Open the popup and check the connection. The desktop app registers the native host for `tempolens@tempolens.local`. Sandboxed Linux builds require a working native messaging portal.
