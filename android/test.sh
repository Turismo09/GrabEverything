#!/bin/sh
# installs the app in the emulator, runs its self test and waits for the result
app=io.github.turismo09.grab

# the emulator says it's ready before it has internet
online() {
    for i in $(seq 40); do
        timeout 5 adb shell ping -c 1 -W 1 pypi.org 2>&1 | grep -q "^PING" && echo "::notice::online after $i tries" && return
        sleep 2
    done
    return 1
}

if ! online; then
    echo "::notice::no internet, starting it again with another dns"
    adb emu kill
    for i in $(seq 30); do adb devices | grep -q "^emulator" || break; sleep 1; done
    "$ANDROID_HOME/emulator/emulator" -port 5554 -avd test -no-window -gpu swiftshader_indirect -no-snapshot -noaudio -no-boot-anim -dns-server 8.8.8.8,1.1.1.1 > emulator.txt 2>&1 &
    timeout 300 adb wait-for-device shell 'while [ "$(getprop sys.boot_completed)" != 1 ]; do sleep 1; done'
    online || echo "::error::the emulator never got online"
fi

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
sed -nE 's/^(ok|skip) +youtube/::notice::\1 youtube/p' log.txt
grep -q "GRAB TEST DONE" log.txt || echo "::error::never finished: $(grep -m1 -A3 "FATAL EXCEPTION\|couldn't start" log.txt | tr '\n' ' ')"
grep -q "GRAB TEST DONE bad=0" log.txt
