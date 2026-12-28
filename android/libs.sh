#!/bin/sh
# looks for libraries ffmpeg wants that aren't in the app
set -e
rm -rf /tmp/apk && mkdir -p /tmp/apk/libs
unzip -q "$1" 'lib/*' -d /tmp/apk
cd /tmp/apk/lib/*/
ls -l
unzip -q libffmpeg.zip.so -d /tmp/apk/libs
have=$(find /tmp/apk/libs -name '*.so*' -exec basename {} \;)
missing=$(find /tmp/apk/libs libffmpeg.so -name '*.so*' -type f -exec readelf -d {} \; 2>/dev/null | sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p' | sort -u |
    grep -vE '^lib(c|m|dl|log|z|android|EGL|GLESv2|GLESv3|OpenSLES|mediandk|camera2ndk|vulkan|jnigraphics|nativewindow|aaudio)\.so$' |
    while read -r lib; do echo "$have" | grep -qx "$lib" || echo "$lib"; done)
[ -z "$missing" ] || { echo "::error::ffmpeg needs: $(echo $missing)"; exit 1; }
echo "ffmpeg has everything"
