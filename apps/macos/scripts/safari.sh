#!/bin/zsh
# Run after build.sh. Both binaries must belong to the same signing team.
set -euo pipefail
app="$1"
identity="${SAFARI_IDENTITY:?Specify a signing identity}"
group="${SAFARI_GROUP:?Specify the provisioned macOS app group}"
project="$(cd "$(dirname "$0")/.." && pwd)"
scratch="$(mktemp -d)"
trap 'rm -rf "$scratch"' EXIT
plugin="$app/Contents/PlugIns/TempoLensSafari.appex"
mkdir -p "$plugin/Contents/MacOS" "$plugin/Contents/Resources"
python3 "$project/../../shared/package_browser.py" safari "$plugin/Contents/Resources"
python3 - "$app" "$plugin" "$scratch" "$group" <<'PY'
import plistlib, sys
from pathlib import Path
app, plugin, scratch = map(Path, sys.argv[1:4])
group = sys.argv[4]
path = app / "Contents/Info.plist"
info = plistlib.loads(path.read_bytes())
info["TempoLensGroup"] = group
path.write_bytes(plistlib.dumps(info))
ext = {key: info[key] for key in ("CFBundleVersion", "CFBundleShortVersionString", "LSMinimumSystemVersion", "TempoLensGroup")}
ext.update(CFBundleIdentifier="com.tempolens.mac.Safari", CFBundlePackageType="XPC!",
           CFBundleName="TempoLens", CFBundleDisplayName="TempoLens", CFBundleExecutable="TempoLensSafari",
           NSExtension=dict(NSExtensionPointIdentifier="com.apple.Safari.web-extension",
                            NSExtensionPrincipalClass="TempoLensSafariHandler"))
(plugin / "Contents/Info.plist").write_bytes(plistlib.dumps(ext))
ent = {"com.apple.security.application-groups": [group]}
(scratch / "app.plist").write_bytes(plistlib.dumps(ent))
ent["com.apple.security.app-sandbox"] = True
(scratch / "plugin.plist").write_bytes(plistlib.dumps(ent))
PY
swiftc -O -application-extension -parse-as-library -Xlinker -e -Xlinker _NSExtensionMain "$project/Safari/Handler.swift" -framework SafariServices -o "$plugin/Contents/MacOS/TempoLensSafari"
if [[ "$identity" != "-" ]]; then
    cp "${SAFARI_APP_PROFILE:?App provisioning profile}" "$app/Contents/embedded.provisionprofile"
    cp "${SAFARI_EXTENSION_PROFILE:?Extension provisioning profile}" "$plugin/Contents/embedded.provisionprofile"
fi
codesign -f -s "$identity" "$app/Contents/Resources/bin/tempolens-host"
codesign -f -s "$identity" --entitlements "$scratch/plugin.plist" "$plugin"
codesign -f -s "$identity" --entitlements "$scratch/app.plist" "$app"
codesign --verify --deep --strict "$app"
