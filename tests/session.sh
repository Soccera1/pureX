#!/bin/sh
set -eu
HOME="$(mktemp -d)"
export HOME
export XDG_CONFIG_HOME="$HOME/.config" XDG_DATA_HOME="$HOME/.local/share"
export XDG_CACHE_HOME="$HOME/.cache" NO_AT_BRIDGE=1
export XDG_CONFIG_DIRS="$HOME/.system"
export PUREX_TERMINAL=xterm
export PUREX_PREVIEW=1
mkdir "$HOME/Destination"
mkdir -p "$XDG_CONFIG_HOME/purex"
echo '{"hide_extensions":true}' > "$XDG_CONFIG_HOME/purex/preferences.json"
echo "PureX" > "$HOME/example.txt"
./purex > "$HOME/.log" 2>&1 &
pid=$!
cleanup() {
    kill "$pid" 2>/dev/null || true
    wait "$pid" || true
    cat "$HOME/.log"
    rm -rf "$HOME"
}
trap cleanup EXIT
wait_for_title() {
    for attempt in $(seq 1 60); do
        if [ "$(xdotool getactivewindow getwindowname 2>/dev/null || true)" = "$1" ]; then
            return
        fi
        sleep .1
    done
    echo "Expected active window $1" >&2
    exit 1
}
click() {
    xdotool mousemove "$1" "$2" click 1
    sleep .25
}
wait_for_title Computer
xdotool key ctrl+v
wait_for_title PureX
xdotool key Return
wait_for_title Computer
xprop -root _NET_WORKAREA | grep '0, 25, 1100, 650'
if ./purex 2>&1 | grep -q "already has a window manager"; then
    echo "Second session refused"
else
    exit 1
fi
click 541 213
wait_for_title "$(basename "$HOME")"
click 443 305
xdotool key ctrl+c
xdotool mousemove 315 305 click --repeat 2 1
wait_for_title Destination
xdotool key ctrl+v
sleep .5
cmp "$HOME/example.txt" "$HOME/Destination/example.txt"
xdotool key ctrl+n
wait_for_title "New Folder"
sleep .3
xdotool key ctrl+a
xdotool type "Test Folder"
xdotool key Return
sleep .5
wait_for_title Destination
test -d "$HOME/Destination/Test Folder"
xdotool key ctrl+2 sleep .3 key ctrl+a sleep .2 key ctrl+d
sleep .7
cmp "$HOME/example.txt" "$HOME/Destination/example copy.txt"
test -d "$HOME/Destination/Test Folder copy"
xdotool key ctrl+1 sleep .3
click 478 211
wait_for_title Computer
click 276 170
xdotool search --onlyvisible --name '^Computer$' && exit 1
click 225 706
wait_for_title Computer
click 641 710
timeout 5 xdotool search --sync --onlyvisible --class XTerm
xdotool key alt+F4
wait_for_title Computer
click 298 170
xdotool getactivewindow getwindowgeometry | grep '1094x'
click 55 37
sleep .4
click 257 170
if xdotool search --onlyvisible --name '^Computer$'; then
    exit 1
fi
xdotool key ctrl+alt+t
timeout 5 xdotool search --sync --onlyvisible --class XTerm
sleep .3
click 20 12
xdotool mousemove 83 125 sleep .3 click 1
wait_for_title "End this PureX session?"
click 592 389
for attempt in $(seq 1 50); do
    if ! kill -0 "$pid" 2>/dev/null; then
        break
    fi
    sleep .1
done
if kill -0 "$pid" 2>/dev/null; then
    echo "Logout timed out" >&2
    exit 1
fi
wait "$pid"
if xdotool search --onlyvisible --class XTerm; then
    exit 1
fi
if grep -E 'Traceback|CRITICAL' "$HOME/.log"; then
    exit 1
fi
echo "PureX integration checks passed"
