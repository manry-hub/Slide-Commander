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

    cat > "$target" <<EOF
[Desktop Entry]
Version=1.0
Type=Application
Name=SlideCommander
Comment=Start SlideCommander phone remote and touchpad
Exec="$LAUNCHER"
Path=$REPO_DIR
Icon=input-touchpad
Terminal=true
Categories=Utility;Office;Presentation;
EOF
    chmod +x "$target"
    echo "Created shortcut: $target"
}

write_desktop "$APPS_DIR/slidecommander.desktop"
if [[ -d "$DESKTOP_DIR" ]]; then
    write_desktop "$DESKTOP_DIR/slidecommander.desktop"
    if command -v gio >/dev/null 2>&1; then
        gio set "$DESKTOP_DIR/slidecommander.desktop" metadata::trusted true 2>/dev/null || true
    fi
fi
