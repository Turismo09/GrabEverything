#!/bin/bash
# makes out/Grab-...-android.apk, and test.apk for the emulator. needs python 3.13, a jdk and gradle
cd "$(dirname "$0")" || exit 1

python3 get.py || { echo "::error::couldn't get ffmpeg"; exit 1; }

build() {
    gradle -q :app:assembleRelease "$@" > gradle.log 2>&1 && return
    cat gradle.log
    grep -E "^(e: |> |error:|ERROR:|.*: error:)|Could not|went wrong" gradle.log | head -8 | sed 's/^/::error::/'
    exit 1
}

# without the secrets it gets signed with a throwaway key, then updating means uninstalling the old one first
if [ -n "$ANDROID_KEY" ]; then
    export ANDROID_KEY_FILE="${RUNNER_TEMP:-/tmp}/grab.p12"
    echo "$ANDROID_KEY" | base64 -d > "$ANDROID_KEY_FILE"
fi
VER=$(sed -n 's/^VERSION = "\([0-9.]*\)".*/\1/p' ../engine.py)
APK=app/build/outputs/apk/release/app-release.apk
mkdir -p ../out
build
cp $APK "../out/Grab-$VER-android.apk"
build -Pemulator
cp $APK ../test.apk
