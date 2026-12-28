#!/bin/bash
# makes out/Grab-...-iphone.ipa. needs a mac with xcode, and xcodegen from homebrew
cd "$(dirname "$0")" || exit 1

command -v xcodegen > /dev/null || brew install -q xcodegen || { echo "::error::couldn't get xcodegen"; exit 1; }
sh get.sh > get.log 2>&1 || { cat get.log; echo "::error::get.sh: $(tail -n 4 get.log | tr '\n' ' ' | cut -c1-900)"; exit 1; }
xcodegen || { echo "::error::xcodegen didn't like project.yml"; exit 1; }

VER=$(sed -n 's/^VERSION = "\([0-9.]*\)".*/\1/p' ../engine.py)
build() {
    xcodebuild -project Grab.xcodeproj -target Grab -configuration Release -sdk "$1" ARCHS="$2" ONLY_ACTIVE_ARCH=NO \
        SYMROOT="$PWD/build" OBJROOT="$PWD/build/obj" MARKETING_VERSION="$VER" CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO > "$1.log" 2>&1 && return
    tail -n 80 "$1.log"
    grep -E "error:|fatal|Undefined symbol" "$1.log" | sort -u | head -9 | cut -c1-600 | sed 's/^/::error::/'
    echo "::error::$1: $(tail -n 6 "$1.log" | tr '\n' ' ' | cut -c1-700)"
    exit 1
}
build iphoneos arm64
build iphonesimulator "$(uname -m)"

rm -rf Payload && mkdir -p Payload ../out
cp -R build/Release-iphoneos/Grab.app Payload/
rm -f "../out/Grab-$VER-iphone.ipa"
zip -qry "../out/Grab-$VER-iphone.ipa" Payload
rm -rf Payload
