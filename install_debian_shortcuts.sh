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

# Remove legacy voice/no-voice shortcuts if present
rm -f "$APPS_DIR/slidecommander-voice.desktop" "$APPS_DIR/slidecommander-no-voice.desktop"

write_desktop "$APPS_DIR/slidecommander.desktop"
if [[ -d "$DESKTOP_DIR" ]]; then
    rm -f "$DESKTOP_DIR/slidecommander-voice.desktop" "$DESKTOP_DIR/slidecommander-no-voice.desktop"
    write_desktop "$DESKTOP_DIR/slidecommander.desktop"
    if command -v gio >/dev/null 2>&1; then
        gio set "$DESKTOP_DIR/slidecommander.desktop" metadata::trusted true 2>/dev/null || true
    fi
fi

# Install GNOME Shell laser pointer extension if GNOME Shell is available
EXT_UUID="slidecommander-laser@slidecommander"
EXT_SRC="$REPO_DIR/gnome_extension/$EXT_UUID"
EXT_DEST="${XDG_DATA_HOME:-$HOME/.local/share}/gnome-shell/extensions/$EXT_UUID"
if [[ -d "$EXT_SRC" ]] && command -v gnome-shell >/dev/null 2>&1; then
    mkdir -p "$EXT_DEST"
    cp -f "$EXT_SRC/metadata.json" "$EXT_SRC/extension.js" "$EXT_DEST/"
    echo "Installed GNOME Shell extension: $EXT_DEST"
    if command -v gnome-extensions >/dev/null 2>&1; then
        gnome-extensions enable "$EXT_UUID" 2>/dev/null || echo "Note: Log out and log back in once, then run: gnome-extensions enable $EXT_UUID"
    fi
fi
