"""
Unit tests for voice.py — UT-03.

keyboard.execute() and time.time are patched so tests run without a
microphone, Whisper model, or real system clock.
"""

from __future__ import annotations

from unittest.mock import MagicMock, call, patch

import pytest

import voice


# ── UT-03: 1500 ms debounce — same command twice within 200 ms fires once ───────

class TestDebounce:
    def test_ut03_same_command_200ms_fires_once(self):
        """UT-03: two identical commands 200 ms apart must fire the callback exactly once."""
        callback = MagicMock()
        state: dict[str, float] = {}

        with patch("voice.time.time", side_effect=[0.0, 0.2]), \
             patch("voice.keyboard.execute"):
            voice._dispatch("next", state, callback)   # t=0.000 — fires
            voice._dispatch("next", state, callback)   # t=0.200 — debounced

        callback.assert_called_once()

    def test_same_command_after_cooldown_fires_twice(self):
        """Commands separated by > 1500 ms must both fire."""
        callback = MagicMock()
        state: dict[str, float] = {}

        with patch("voice.time.time", side_effect=[0.0, 1.6]), \
             patch("voice.keyboard.execute"):
            voice._dispatch("next", state, callback)   # t=0.000 — fires
            voice._dispatch("next", state, callback)   # t=1.600 — fires again

        assert callback.call_count == 2

    def test_different_commands_within_200ms_both_fire(self):
        """Different commands have independent cooldown buckets."""
        callback = MagicMock()
        state: dict[str, float] = {}

        with patch("voice.time.time", side_effect=[0.0, 0.1]), \
             patch("voice.keyboard.execute"):
            voice._dispatch("next", state, callback)   # t=0.000 — fires "next"
            voice._dispatch("back", state, callback)   # t=0.100 — fires "back" (separate bucket)

        assert callback.call_count == 2

    def test_debounced_call_returns_false(self):
        """_dispatch must return False when a command is suppressed."""
        state: dict[str, float] = {}

        with patch("voice.time.time", side_effect=[0.0, 0.1]), \
             patch("voice.keyboard.execute"):
            first  = voice._dispatch("next", state, None)
            second = voice._dispatch("next", state, None)

        assert first  is True
        assert second is False

    def test_no_keyword_returns_false(self):
        """Text with no trigger keyword must return False without firing anything."""
        callback = MagicMock()
        state: dict[str, float] = {}

        with patch("voice.keyboard.execute"):
            result = voice._dispatch("hello world how are you", state, callback)

        assert result is False
        callback.assert_not_called()

    @pytest.mark.parametrize("phrase,expected", [
        ("next", "next"),
        ("NEXT", "next"),
        ("next!", "next"),
        ("  Next?  ", "next"),
        ("thanks", "next"),
        ("Thanks!", "next"),
        ("x", "next"),
        ("X", "next"),
        ("es", "next"),
        ("ES.", "next"),
        ("night", "next"),
        ("night.", "next"),
        ("back", "back"),
        ("Back.", "back"),
        ("BACK", "back"),
        ("back!", "back"),
        ("bye", "back"),
        ("Bye.", "back"),
        ("wait", "back"),
        ("WAIT!", "back"),
        ("right", "back"),
        ("Right?", "back"),
    ])
    def test_exact_normalized_commands_dispatch(self, phrase, expected):
        """Exact normalized 'next'/'back' aliases (with case/punctuation) dispatch."""
        callback = MagicMock()
        state: dict[str, float] = {}

        with patch("voice.time.time", return_value=0.0), \
             patch("voice.keyboard.execute") as mock_exec:
            result = voice._dispatch(phrase, state, callback)

        assert result is True
        mock_exec.assert_called_once_with(expected)
        callback.assert_called_once_with(expected)

    @pytest.mark.parametrize("phrase", [
        "thanks for coming",
        "wait a moment",
        "right now",
        "back to the topic",
        "good night",
        "go back",
        "let's go back",
        "the next slide",
        "next topic",
        "move forward",
        "forward",
        "previous",
        "prev",
        "start",
        "first",
        "last",
        "pause",
        "open",
        "close",
        "slide 5",
        "",
        "   ",
    ])
    def test_invalid_or_conversational_phrases_never_trigger_keyboard(self, phrase):
        """Conversational phrases and removed commands must return False without calling keyboard.execute."""
        callback = MagicMock()
        state: dict[str, float] = {}

        with patch("voice.time.time", return_value=0.0), \
             patch("voice.keyboard.execute") as mock_exec:
            result = voice._dispatch(phrase, state, callback)

        assert result is False
        mock_exec.assert_not_called()
        callback.assert_not_called()


# ── Wake-word regex tests (FR-04-WW) ──────────────────────────────────────────

class TestWakeWordRegex:
    """Verify _WAKE_RE / _SLEEP_RE match ON and OFF as whole words."""

    @pytest.mark.parametrize("phrase", ["on", "voice on", "turn on"])
    def test_wake_on_matches(self, phrase):
        assert voice._WAKE_RE.search(phrase) is not None

    @pytest.mark.parametrize("phrase", ["onto", "only", "gone", "bonus"])
    def test_wake_on_no_false_positive(self, phrase):
        assert voice._WAKE_RE.search(phrase) is None

    @pytest.mark.parametrize("phrase", ["off", "voice off", "turn off"])
    def test_sleep_off_matches(self, phrase):
        assert voice._SLEEP_RE.search(phrase) is not None

    @pytest.mark.parametrize("phrase", ["offset", "offline", "coffee"])
    def test_sleep_off_no_false_positive(self, phrase):
        assert voice._SLEEP_RE.search(phrase) is None
