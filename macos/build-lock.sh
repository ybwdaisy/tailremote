#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export TAILREMOTE_SKIP_WEBRTC=1
swift build -c release --product TailRemote -Xswiftc -DTAILREMOTE_RELEASE_APP
products=$(swift build -c release --show-bin-path)
mkdir -p dist
stage=$(mktemp -d "$PWD/dist/build.XXXXXX")
app="$stage/TailRemote Lock.app"
c="$app/Contents"
mkdir -p "$c"/{MacOS,Library/LaunchDaemons,Resources,Helpers}
cp Packaging/Info.plist "$c/"
cp Packaging/TailRemote.icns ../LICENSE ../THIRD_PARTY_LICENSES.md "$c/Resources/"
cp Packaging/local.tailremote.lock.daemon.plist "$c/Library/LaunchDaemons/"
cp "$products/TailRemote" "$c/MacOS/"
cp -R ../web "$c/Resources/Web"
xcrun clang -O2 -fobjc-arc -Wall -Wextra -Werror LockPanel.m -framework Foundation -framework IOKit -framework CoreGraphics -o "$c/Helpers/LockPanel"
codesign --force --sign - --timestamp=none "$c/Helpers/LockPanel"
codesign --force --sign - --timestamp=none "$app"
codesign --verify --strict --deep "$app"
"$c/Helpers/LockPanel" --self-test
if [[ "${1:-}" == --stage ]]; then
  echo "$app"
  exit 0
fi
if [[ -e "dist/TailRemote Lock.app" ]]; then
  mv "dist/TailRemote Lock.app" "$stage/previous.app"
fi
mv "$app" dist/
echo "$PWD/dist/TailRemote Lock.app"
