#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LAUNCHER="$REPO_DIR/start.sh"

if [[ ! -f "$LAUNCHER" ]]; then
    echo "Error: Launcher not found at '$LAUNCHER'." >&2
    exit 1
fi
chmod +x "$LAUNCHER"

APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
DESKTOP_DIR="${XDG_DESKTOP_DIR:-$HOME/Desktop}"
mkdir -p "$APPS_DIR"

write_desktop() {
    local target="$1"
    local name="$2"
    local args="$3"
    local comment="$4"

    cat > "$target" <<EOF
[Desktop Entry]
Version=1.0
Type=Application
Name=$name
Comment=$comment
Exec="$LAUNCHER" $args
Path=$REPO_DIR
Icon=input-touchpad
Terminal=true
Categories=Utility;Office;Presentation;
EOF
    chmod +x "$target"
    echo "Created shortcut: $target"
}

entries=(
    "slidecommander-voice.desktop|SlideCommander (Voice)|--voice|Start SlideCommander with voice control and phone remote"
    "slidecommander-no-voice.desktop|SlideCommander (No Voice)|--no-voice|Start SlideCommander with phone remote only (voice disabled)"
)

for entry in "${entries[@]}"; do
    IFS='|' read -r filename name args comment <<< "$entry"
    write_desktop "$APPS_DIR/$filename" "$name" "$args" "$comment"
    if [[ -d "$DESKTOP_DIR" ]]; then
        write_desktop "$DESKTOP_DIR/$filename" "$name" "$args" "$comment"
        if command -v gio >/dev/null 2>&1; then
            gio set "$DESKTOP_DIR/$filename" metadata::trusted true 2>/dev/null || true
        fi
    fi
done
