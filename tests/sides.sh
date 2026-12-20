#!/bin/sh
set -eu
HOME=$(mktemp -d)
export HOME XDG_CONFIG_HOME="$HOME/.config" XDG_DATA_HOME="$HOME/.local/share"
export NO_AT_BRIDGE=1 PUREX_AUTOSTART=0 PUREX_PREVIEW=1
mkdir -p "$XDG_CONFIG_HOME/purex"
cleanup() {
    if [ -n "$pid" ]; then
        kill "$pid" || true
        wait "$pid" || true
    fi
    cat "$HOME/log"
    rm -rf "$HOME"
}
pid=
trap cleanup EXIT
for edge in left right; do
    printf '{"dock_edge":"%s"}\n' "$edge" > "$XDG_CONFIG_HOME/purex/preferences.json"
    ./purex >> "$HOME/log" 2>&1 &
    pid=$!
    timeout 8 xdotool search --onlyvisible --sync --name '^Computer$'
    sleep .7
    if [ "$edge" = left ]; then
        xprop -root _NET_WORKAREA | grep '74, 25, 1026, 725'
    else
        xprop -root _NET_WORKAREA | grep '0, 25, 1026, 725'
    fi
    kill "$pid"
    wait "$pid" || true
    pid=
done
if grep -E 'Traceback|CRITICAL' "$HOME/log"; then
    exit 1
fi
echo "Side Dock checks passed"
