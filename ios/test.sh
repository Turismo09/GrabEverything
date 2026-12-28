#!/bin/bash
# installs the app in the iphone simulator, runs its self test and waits for the result
app=io.github.turismo09.grab
id=$(xcrun simctl list devices available -j | python3 -c "
import json, sys
found = [d['udid'] for runtime, all in json.load(sys.stdin)['devices'].items() if 'iOS' in runtime for d in all if d['name'].startswith('iPhone')]
print(found[-1])")
xcrun simctl bootstatus "$id" -b
xcrun simctl install "$id" "$1" || exit 1
home="$(xcrun simctl get_app_container "$id" $app data)/Library/Application Support/Grab"
mkdir -p "$home"
python3 -m pip install -q imageio-ffmpeg
ffmpeg=$(python3 -c "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())")
make() { "$ffmpeg" -v error -y -f lavfi -i testsrc2=s=640x360:d=4 -f lavfi -i sine=d=4 "$@"; }
make -c:v libx264 -crf 12 -pix_fmt yuv420p -c:a aac "$home/test-clip.mp4"
# in pieces, like youtube sends them
make -map 0:v -c:v libx264 -pix_fmt yuv420p -movflags +dash+frag_keyframe+empty_moov "$home/test-video.mp4"
make -map 1:a -c:a aac -movflags +dash+frag_keyframe+empty_moov "$home/test-audio.m4a"
start=$(date "+%Y-%m-%d %H:%M:%S")
xcrun simctl launch "$id" $app --test
for i in $(seq 200); do
    grep -q "^DONE" "$home/test.txt" 2>/dev/null && break
    sleep 3
done
if ! cat "$home/test.txt"; then
    xcrun simctl spawn "$id" log show --style compact --start "$start" --predicate 'process == "Grab"' | grep -v "CFNetwork\|UIKit\|RunningBoard" | tail -80 | tee log.txt
    echo "::error::never finished: $(grep -iE "error|exception|traceback" log.txt | tail -3 | tr '\n' ' ' | cut -c1-600)"
    for crash in ~/Library/Logs/DiagnosticReports/Grab*.ips; do
        [ -e "$crash" ] && echo "::error::crashed: $(tail -n +2 "$crash" | python3 -c "
import json, sys
c = json.load(sys.stdin); t = c['threads'][c.get('faultingThread', 0)]
print(c['exception'], c.get('asi', ''), [f.get('symbol') for f in t['frames'][:12]])" | cut -c1-900)"
    done
    exit 1
fi
sed -n 's/^FAIL */::error::/p' "$home/test.txt"
sed -nE 's/^(ok|skip) +youtube/::notice::\1 youtube/p' "$home/test.txt"
grep -q "^DONE bad=0" "$home/test.txt"
