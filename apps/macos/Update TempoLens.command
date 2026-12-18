#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ "$(uname -s)" != Darwin ]]; then echo "Run this update on your Mac."; exit 1; fi
if pgrep -x TempoLens >/dev/null; then
  echo "Choose Stop Tracker from the TempoLens menu bar, then run this update again."
  exit 1
fi
xcode-select -p >/dev/null || { echo "Install Xcode Command Line Tools with xcode-select --install first."; exit 1; }
target=/Applications/TempoLens.app
if [[ ! -w /Applications && ! -d "$target" ]]; then
  mkdir -p "$HOME/Applications"
  target="$HOME/Applications/TempoLens.app"
fi
if [[ ! -w "$(dirname "$target")" ]]; then
  echo "Cannot write to Applications. Build with ./scripts/build.sh and copy build/TempoLens.app to Applications in Finder."
  exit 1
fi
stage="$(mktemp -d "$(dirname "$target")/.tempolens-build.XXXXXX")"
trap 'rm -rf "$stage"' EXIT
/bin/zsh scripts/build.sh "$stage/TempoLens.app"
codesign --verify --deep --strict "$stage/TempoLens.app"
backup=""
if [[ -e "$target" ]]; then
  [[ "$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$target/Contents/Info.plist")" == com.tempolens.mac ]] || exit 1
  backup="$HOME/Downloads/TempoLens-backup-$(date +%Y%m%d-%H%M%S).zip"
  ditto -c -k --keepParent "$target" "$backup"
  mv "$target" "$stage/previous.app"
fi
if ! mv "$stage/TempoLens.app" "$target"; then
  if [[ -d "$stage/previous.app" ]]; then mv "$stage/previous.app" "$target"; fi
  exit 1
fi
open "$target"
echo "Updated $target. Keep Ubuntu online for the next sync."
if [[ -n "$backup" ]]; then echo "Previous app saved at $backup"; fi
