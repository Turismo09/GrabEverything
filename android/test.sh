#!/bin/sh
# installs the app in the emulator, runs its self test and waits for the result
app=io.github.turismo09.grab
adb install -r "$1" || exit 1
adb shell pm grant $app android.permission.POST_NOTIFICATIONS
adb logcat -c
adb shell am start -W -n $app/.MainActivity --ez test true
for i in $(seq 120); do
    adb logcat -d -v raw -s python.stdout python.stderr Grab AndroidRuntime > log.txt
    grep -q "GRAB TEST DONE\|FATAL EXCEPTION\|couldn't start" log.txt && break
    sleep 3
done
cat log.txt
sed -n 's/^FAIL */::error::/p' log.txt
grep -q "GRAB TEST DONE" log.txt || echo "::error::never finished: $(grep -m1 -A3 "FATAL EXCEPTION\|couldn't start" log.txt | tr '\n' ' ')"
grep -q "GRAB TEST DONE bad=0" log.txt
