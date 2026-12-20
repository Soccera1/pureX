#!/bin/sh
set -eu
HOME="$(mktemp -d)"
export HOME
export XDG_CONFIG_HOME="$HOME/.config" XDG_DATA_HOME="$HOME/.local/share"
export XDG_CONFIG_DIRS="$HOME/.system" XDG_CACHE_HOME="$HOME/.cache"
export NO_AT_BRIDGE=1 PUREX_AUTOSTART=1 SHELL=/bin/sh
export PUREX_PREVIEW=1
unset PUREX_TERMINAL PUREX_EDITOR PUREX_BROWSER
mkdir -p "$XDG_CONFIG_HOME/autostart" "$XDG_CONFIG_DIRS/autostart"
for name in enabled disabled overridden; do
    cat > "$XDG_CONFIG_DIRS/autostart/$name.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=$name
OnlyShowIn=PureX;
Exec=/usr/bin/touch $HOME/$name
EOF
done
echo "Hidden=true" >> "$XDG_CONFIG_DIRS/autostart/disabled.desktop"
cp "$XDG_CONFIG_DIRS/autostart/disabled.desktop" "$XDG_CONFIG_HOME/autostart/overridden.desktop"
mkdir -p "$XDG_CONFIG_HOME/purex"
echo '{"login_apps":["Calculator"]}' > "$XDG_CONFIG_HOME/purex/preferences.json"
./purex > "$HOME/.log" 2>&1 &
pid=$!
cleanup() {
    kill "$pid" 2>/dev/null || true
    wait "$pid" || true
    cat "$HOME/.log"
    rm -rf "$HOME"
}
trap cleanup EXIT
window() {
    timeout 6 xdotool search --onlyvisible --sync --name "$1" | head -n1 | grep .
}
window '^Computer$'
startup=$(window '^Calculator$')
xdotool windowactivate --sync "$startup" key ctrl+w
sleep .6
test -e "$HOME/enabled"
test ! -e "$HOME/disabled"
test ! -e "$HOME/overridden"
xdotool mousemove 380 715 click 1
window '^Applications$'
xdotool sleep .3 mousemove 440 308 click --repeat 2 1
window '^Utilities$'
xdotool key BackSpace
window '^Applications$'
xdotool sleep .3 mousemove 440 405 click --repeat 2 1
window '^Calculator$'
xdotool sleep .4 key ctrl+w sleep .6 mousemove 450 716 click 1
window '^Start Page — Internet Explorer$'
xdotool key ctrl+w sleep .6
window '^Applications$'
xdotool mousemove 478 211 click 1
window '^Computer$'
xdotool mousemove 706 713 click 1
window '^System Preferences$'
sleep .3
xdotool mousemove 300 328 click 1 mousemove 772 540 click 1
sleep .5
grep '"small": true' "$XDG_CONFIG_HOME/purex/preferences.json"
xprop -root _NET_WORKAREA | grep '0, 25, 1100, 668'
notify-send --expire-time=4000 "PureX" "Integration check"
window "PureX Notification"
mkdir -p "$HOME/Desktop"
echo original > "$HOME/Desktop/sample.txt"
sleep .6
xdotool mousemove 1050 258 click 1
editor=$(window "sample.txt — TextEdit")
xdotool key ctrl+a
xdotool type "Saved through the menu bar"
xdotool key ctrl+w
window '^TextEdit$'
xdotool key Escape
sleep .3
xdotool getactivewindow getwindowname | grep "sample.txt"
xdotool mousemove 124 12 click 1 sleep .5 mousemove 154 87 sleep .3 click 1
sleep .5
grep "Saved through the menu bar" "$HOME/Desktop/sample.txt"
xdotool key ctrl+alt+t
terminal=$(window "^Terminal$")
sleep .4
xdotool type "touch terminal-ready"
xdotool key Return
sleep .4
test -e "$HOME/terminal-ready"
shell=$(xdotool search --onlyvisible --name '^Computer$' getwindowpid)
test "$(ps -o ppid= -p "$shell" | tr -d ' ')" = "$pid"
kill -KILL "$shell"
sleep 1
window '^Computer$'
sleep .3
xprop -root _NET_WORKAREA | grep '0, 25, 1100, 668'
xdotool getwindowname "$editor" | grep "sample.txt"
xdotool getwindowname "$terminal" | grep "Terminal"
xdotool key super+space
search=$(window "Find Applications")
xdotool windowactivate --sync "$search" key Escape sleep .3
if xdotool search --onlyvisible --name "Find Applications"; then
    exit 1
fi
gdbus call --session --dest org.freedesktop.FileManager1 --object-path /org/freedesktop/FileManager1 \
    --method org.freedesktop.FileManager1.ShowItems "['file://$HOME/Desktop/sample.txt']" ""
sleep .4
xdotool getactivewindow getwindowname | grep '^Desktop$'
xdotool key ctrl+i
window '^Get Info$'
xdotool key Escape sleep .2 key ctrl+t sleep .2 key ctrl+j
window '^View Options$'
xdotool key Return sleep .3 key ctrl+3 sleep .3 key ctrl+1
cp screenshot.png "$HOME/Desktop/Example.png"
xdotool key super+f
window '^Find Files$'
xdotool type "Example.png"
sleep .7
xdotool key Return
window "Example.png — Preview"
xdotool key ctrl+r sleep .2 key ctrl+w
if grep -E 'Traceback|CRITICAL' "$HOME/.log"; then
    exit 1
fi
echo "PureX desktop services passed"
