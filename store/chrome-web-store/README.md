# Chrome Web Store release

## Prepare and upload

1. From the repository root, run `python3 store/chrome-web-store/package.py`. The generated ZIP contains the Manifest V3 extension at its root. The development key is omitted from the store ZIP.
2. In the [Developer Dashboard](https://chrome.google.com/webstore/devconsole/), add a new item and upload the ZIP.
3. Copy the description and permission explanations from [listing.md](listing.md). Upload at least one screenshot from `images/`. The small promotional image is optional.
4. Host [privacy-policy.md](privacy-policy.md) at a publicly accessible HTTPS URL and enter that URL in the dashboard. A public repository’s rendered file URL works if accessible without signing in. Verify it in a private window.
5. Complete the privacy form, distribution settings and trader declaration accurately. Submit for review when ready.

## Connect the published extension

The store assigns an extension ID. After the first upload, copy the 32-character ID from the dashboard into `shared/store-extension-id.txt` and rebuild the Mac app and reinstall Ubuntu. The desktop host configurations then allow both the published and unpacked IDs. Do not put the store ID into the development manifest key.

- macOS — Run `apps/macos/scripts/build.sh` and install the rebuilt app. Launch it once to register the native host.
- Ubuntu — Include `shared/store-extension-id.txt` and `apps/ubuntu/extension_ids.py` in the release package, then run the normal installer. The installer copies the ID into the installed app folder. The browser repair script uses the same ID.
- Test the store-installed extension in Chrome and Brave on both systems. Remove or disable the unpacked copy during testing to avoid duplicate tracking. Check that the popup reports connected and domains appear in TempoLens.

The ID file is intentionally empty until the dashboard assigns an ID. Store installation and review cannot be verified before that step. Snap browser confinement may require the existing Ubuntu browser repair procedure.

## Updates

Increase the extension version in `shared/browser-extension/manifest.json` before packaging an update. Upload the new ZIP to the existing dashboard item to retain its store ID. Review the privacy disclosures whenever behavior or permissions change.

## Assets and testing

Screenshots show the real popup with illustrative demo state. No personal browsing history is included. `render-assets.py` composes the artwork from popup captures and the extension icon. It requires Pillow and Arial fonts. The preview capture script uses an isolated Brave profile and a demo-only service worker.

Run `python3 -m unittest discover -s tests -p 'test_store_release.py'` to verify packaging and native host ID validation.
