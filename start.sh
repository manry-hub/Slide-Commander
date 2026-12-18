#!/usr/bin/env bash
set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR" || exit 1

VENV_PY="$SCRIPT_DIR/.venv/bin/python"

if [[ ! -x "$VENV_PY" ]]; then
    echo "[SlideCommander] Virtual environment not found at:"
    echo "  $VENV_PY"
    echo
    echo "Run setup first:"
    echo "  python3 -m venv .venv"
    echo "  source .venv/bin/activate"
    echo "  pip install -r requirements.txt"
    echo
    read -r -p "Press Enter to exit..." _
    exit 1
fi

PASS_ARGS=()

if [[ $# -eq 0 ]]; then
    echo
    echo "=================================="
    echo "  SlideCommander Launcher"
    echo "=================================="
    echo "  [1] Voice + Phone Remote (default)"
    echo "  [2] Phone Remote Only (--no-voice)"
    echo "  [3] Wake-Word Mode (--wake-word)"
    echo "=================================="
    read -r -p "Select mode [1-3]: " CHOICE
    case "$CHOICE" in
        2) PASS_ARGS+=("--no-voice") ;;
        3) PASS_ARGS+=("--wake-word") ;;
        *) ;;
    esac
else
    for arg in "$@"; do
        if [[ "${arg,,}" != "--voice" ]]; then
            PASS_ARGS+=("$arg")
        fi
    done
fi

# Run with 'sg uinput' if /dev/uinput isn't writable yet in this session
# but the user is already a member of the 'uinput' group.
if [[ -e /dev/uinput && ! -w /dev/uinput ]] && getent group uinput 2>/dev/null | grep -qw "$USER"; then
    CMD=$(printf '%q ' "$VENV_PY" "$SCRIPT_DIR/main.py" "${PASS_ARGS[@]}")
    sg uinput -c "$CMD"
    EXIT_CODE=$?
else
    "$VENV_PY" "$SCRIPT_DIR/main.py" "${PASS_ARGS[@]}"
    EXIT_CODE=$?
fi

if [[ $EXIT_CODE -ne 0 && $EXIT_CODE -ne 130 ]]; then
    echo
    echo "[SlideCommander] Exited with code $EXIT_CODE."
    read -r -p "Press Enter to exit..." _
fi

exit "$EXIT_CODE"
