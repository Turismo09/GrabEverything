#!/bin/sh
# gets everything the iphone app needs into this folder. needs a mac
set -e
cd "$(dirname "$0")"
TAG=3.13-b20

[ -d Python.xcframework ] || curl -sSfL "https://github.com/beeware/Python-Apple-support/releases/download/$TAG/Python-3.13-iOS-support.${TAG#3.13-}.tar.gz" | tar -xzf -

rm -rf app && mkdir app
cp ../engine.py ../convert.py ../compress.py ../spotify.py ../updater.py ../art.py ../brands.py ../check.py app/
cp -R ../phone/phone.py ../phone/solver.py ../phone/apple.py ../phone/page app/

# yt-dlp's other parts (brotli, faster crypto) don't exist for iphones, it works without them
for KIND in iphoneos iphonesimulator; do
    ARCH=arm64
    [ $KIND = iphonesimulator ] && ARCH=$(uname -m)  # that one runs on the mac itself
    rm -rf "packages.$KIND"
    python3 -m pip install -q --target "packages.$KIND" --only-binary=:all: --python-version 3.13 --implementation cp --abi cp313 --abi abi3 --abi none \
        --platform "ios_13_0_${ARCH}_$KIND" --platform "ios_15_0_${ARCH}_$KIND" --platform any \
        yt-dlp yt-dlp-ejs mutagen certifi requests urllib3 websockets openpyxl pillow backports.zstd
    rm -rf "packages.$KIND/bin"
done
