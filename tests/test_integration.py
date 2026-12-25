"""
Integration tests — Phase 4.2.

IT-01 through IT-05b: prove the WebSocket control pipeline is correctly
wired end-to-end without touching real hardware.

  Pipeline: WebSocket command / mouse_zoom → keyboard module → pyautogui

All pyautogui calls are intercepted via the conftest.py stub so no ghost
keystrokes are sent to the host machine.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

import server
import keyboard


# ── Fixture: direct handler testing (no flask_socketio test_client needed) ───

@pytest.fixture
def ws_env(monkeypatch):
    """
    Inject a mock keyboard callback and capture server.emit output.
    No network stack required — tests the handler logic directly.
    """
    mock_cb = MagicMock()
    emitted: list[dict] = []

    def _capture(event: str, payload: dict) -> None:
        emitted.append({"name": event, "args": [payload]})

    server._keyboard_callback = mock_cb
    monkeypatch.setattr(server, "emit", _capture)
    yield mock_cb, emitted
    server._keyboard_callback = None


# ── Pipeline: WebSocket handler → keyboard callback ──────────────────────────

class TestWebSocketIntegration:
    def test_it01_next_command_invokes_callback(self, ws_env):
        """IT-01: command(next) → keyboard_callback called with 'next'."""
        mock_cb, _ = ws_env
        server.handle_command({"action": "next", "source": "button"})
        mock_cb.assert_called_once_with("next")

    def test_it02_command_returns_ack(self, ws_env):
        """IT-02: valid command always emits an ack event."""
        _, emitted = ws_env
        server.handle_command({"action": "back", "source": "button"})
        assert any(e["name"] == "ack" for e in emitted)

    def test_it03_ack_echoes_action(self, ws_env):
        """IT-03: ack payload contains the original action string."""
        _, emitted = ws_env
        server.handle_command({"action": "first", "source": "button"})
        acks = [e for e in emitted if e["name"] == "ack"]
        assert acks
        assert acks[0]["args"][0]["action"] == "first"

    def test_it04_unknown_action_returns_error(self, ws_env):
        """IT-04: unknown action emits error event, callback never called."""
        mock_cb, emitted = ws_env
        server.handle_command({"action": "fly", "source": "button"})
        assert any(e["name"] == "error" for e in emitted)
        mock_cb.assert_not_called()

    def test_it05_all_valid_actions_invoke_callback(self, ws_env):
        """IT-05: every allowed action reaches the keyboard callback."""
        mock_cb, _ = ws_env
        all_actions = ("next", "back", "first", "last", "pause", "open", "close")
        for action in all_actions:
            server.handle_command({"action": action, "source": "button"})
        assert mock_cb.call_count == len(all_actions)
        dispatched = set(c.args[0] for c in mock_cb.call_args_list)
        assert dispatched == set(all_actions)

    def test_it05b_mouse_zoom_delegates_and_clamps(self):
        """IT-05b: handle_mouse_zoom clamps dy to [-10, 10] and calls keyboard.zoom_mouse."""
        with patch.object(keyboard, "zoom_mouse") as mock_zoom:
            server.handle_mouse_zoom({"dy": 2})
            mock_zoom.assert_called_once_with(2)
            mock_zoom.reset_mock()

            server.handle_mouse_zoom({"dy": 50})
            mock_zoom.assert_called_once_with(10)
            mock_zoom.reset_mock()

            server.handle_mouse_zoom({"dy": -50})
            mock_zoom.assert_called_once_with(-10)
            mock_zoom.reset_mock()

            server.handle_mouse_zoom({"dy": 0})
            mock_zoom.assert_not_called()
