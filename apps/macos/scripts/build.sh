#!/bin/zsh
set -euo pipefail
project_dir="$(cd "$(dirname "$0")/.." && pwd)"
extension_dir="$project_dir/../../shared/browser-extension"
app_path="${1:-$project_dir/build/TempoLens.app}"
contents="$app_path/Contents"
scratch="$(mktemp -d)"
trap 'rm -rf "$scratch"' EXIT
mkdir -p "$contents/MacOS" "$contents/Resources/bin"
swift "$project_dir/scripts/icon.swift" "$scratch/master.png"

mkdir -p "$scratch/TempoLens.iconset"
for dimension in 16 32 128 256 512; do
  sips -z "$dimension" "$dimension" "$scratch/master.png" --out "$scratch/TempoLens.iconset/icon_${dimension}x${dimension}.png" >/dev/null
  double=$((dimension * 2))
  sips -z "$double" "$double" "$scratch/master.png" --out "$scratch/TempoLens.iconset/icon_${dimension}x${dimension}@2x.png" >/dev/null
done
iconutil -c icns "$scratch/TempoLens.iconset" -o "$contents/Resources/TempoLens.icns"
swiftc -O "$project_dir/Sources/Host.swift" -o "$contents/Resources/bin/tempolens-host"
swiftc -O -parse-as-library "$project_dir/Sources/Tracker.swift" "$project_dir/Sources/Sync.swift" "$project_dir/Sources/SyncHost.swift" "$project_dir/Sources/SyncDelta.swift" "$project_dir/Sources/WeeklyInsights.swift" "$project_dir/Sources/WeeklyAggregation.swift" "$project_dir/Sources/DeltaStore.swift" "$project_dir/Sources/Design.swift" "$project_dir/Sources/Views.swift" "$project_dir/Sources/App.swift" -framework SwiftUI -framework AppKit -o "$contents/MacOS/TempoLens"
mkdir -p "$contents/Resources/sync"
cp "$project_dir/scripts/sync_host.py" "$project_dir/../ubuntu/sync.py" "$project_dir/../ubuntu/sync_delta.py" "$project_dir/../ubuntu/sync_client.py" "$contents/Resources/sync/"
rm -rf "$contents/Resources/extension"
cp -R "$extension_dir" "$contents/Resources/extension"
cp "$extension_dir/../store-extension-id.txt" "$contents/Resources/store-extension-id.txt"
cat > "$contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>com.tempolens.mac</string>
<key>CFBundleName</key><string>TempoLens</string>
<key>CFBundleDisplayName</key><string>TempoLens</string>
<key>CFBundleExecutable</key><string>TempoLens</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>0.4.0</string>
<key>CFBundleVersion</key><string>32</string>
<key>CFBundleIconFile</key><string>TempoLens</string>
<key>LSMinimumSystemVersion</key><string>14.0</string>
<key>NSAppTransportSecurity</key><dict>
  <key>NSAllowsLocalNetworking</key><true/>
  <key>NSExceptionDomains</key><dict>
    <key>10.0.0.0/8</key><dict><key>NSExceptionAllowsInsecureHTTPLoads</key><true/></dict>
    <key>172.16.0.0/12</key><dict><key>NSExceptionAllowsInsecureHTTPLoads</key><true/></dict>
    <key>192.168.0.0/16</key><dict><key>NSExceptionAllowsInsecureHTTPLoads</key><true/></dict>
    <key>100.64.0.0/10</key><dict><key>NSExceptionAllowsInsecureHTTPLoads</key><true/></dict>
    <key>127.0.0.0/8</key><dict><key>NSExceptionAllowsInsecureHTTPLoads</key><true/></dict>
    <key>169.254.0.0/16</key><dict><key>NSExceptionAllowsInsecureHTTPLoads</key><true/></dict>
  </dict>
</dict>
<key>NSLocalNetworkUsageDescription</key><string>TempoLens syncs activity with your paired devices on your local network.</string>
<key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST
codesign --force --sign - "$contents/Resources/bin/tempolens-host"
codesign --force --deep --sign - "$app_path"
echo "Built $app_path"
