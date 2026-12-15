#!/bin/zsh
# Builds "Repo Monitor.app" and installs it in ~/Applications.
# Run again after moving the repo-monitor folder or changing the Swift code.
set -e
cd "$(dirname "$0")"
FOLDER="$(cd .. && pwd)"
PYTHON="$(command -v python3)"
BUILD="$(mktemp -d)"   # outside Documents: cloud-sync attributes break codesign
trap 'rm -rf "$BUILD"' EXIT
APP="$BUILD/Repo Monitor.app"
DEST="$HOME/Applications/Repo Monitor.app"

mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources" "$BUILD/icon.iconset"

swiftc -O -o "$APP/Contents/MacOS/RepoMonitor" RepoMonitor.swift
swiftc -O -o "$BUILD/makeicon" MakeIcon.swift
"$BUILD/makeicon" "$BUILD/icon.png"
for s in 16 32 128 256 512; do
  sips -z $s $s "$BUILD/icon.png" --out "$BUILD/icon.iconset/icon_${s}x${s}.png" >/dev/null
  sips -z $((s*2)) $((s*2)) "$BUILD/icon.png" --out "$BUILD/icon.iconset/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$BUILD/icon.iconset" -o "$APP/Contents/Resources/AppIcon.icns"

cat > "$APP/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Repo Monitor</string>
  <key>CFBundleDisplayName</key><string>Repo Monitor</string>
  <key>CFBundleIdentifier</key><string>local.repo-monitor</string>
  <key>CFBundleExecutable</key><string>RepoMonitor</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
  <key>RMFolder</key><string>$FOLDER</string>
  <key>RMPython</key><string>$PYTHON</string>
</dict></plist>
EOF

xattr -cr "$APP"
codesign --force --deep -s - "$APP"
mkdir -p "$HOME/Applications"
rm -rf "$DEST" && cp -R "$APP" "$DEST"
rm -rf "$BUILD"
echo "Installed: $DEST"
