"""
Voice recognition module — Layer 2 of the dependency DAG.

Captures microphone audio via sounddevice and runs keyword spotting
with faster-whisper. Calls keyboard.execute() directly on a match;
does NOT import server.py (avoids circular dependency).

An optional on_command callback injected by main.py is called after
the key press so server.py can broadcast a voice-event ack to clients.
"""

from __future__ import annotations

import queue as _queue
import re
import threading
import time
import traceback
from typing import Callable, Optional

import keyboard
from config import Config

_SAMPLE_RATE = 16_000
_BLOCK_DURATION_S = 0.5
_BLOCK_SAMPLES = int(_SAMPLE_RATE * _BLOCK_DURATION_S)
_WINDOW_BLOCKS = 3          # 1.5-second audio window per Whisper call
_STEP_BLOCKS = 1            # slide by 0.5 s — inference runs every ~0.5 s
_COMMAND_COOLDOWN_S = 1.5   # must exceed step interval (1.0 s) to prevent overlap-window duplicates

_PUNCT_RE = re.compile(r"[^\w\s]")  # strip everything that isn't a word char or space

# Wake-word gate (FR-04-WW): only active when cfg.wake_word is True.
# "ON" activates, "OFF" deactivates. 30 s idle timeout is a safety net.
_WAKE_RE  = re.compile(r"\bon\b")
_SLEEP_RE = re.compile(r"\boff\b")
_WAKE_TIMEOUT_S = 30.0

# Exact normalized voice phrase → SlideCommander action.
_KEYWORD_MAP: dict[str, str] = {
    "next":   "next",
    "thanks": "next",
    "x":      "next",
    "es":     "next",
    "night":  "next",
    "back":   "back",
    "bye":    "back",
    "wait":   "back",
    "right":  "back",
}


def _clean(raw: str) -> str:
    """Lowercase and strip punctuation from a Whisper transcript segment."""
    return _PUNCT_RE.sub("", raw.lower()).strip()


def _fire_command(
    command: str,
    on_command: Optional[Callable[[str], None]],
) -> bool:
    """Execute *command* and invoke *on_command*, isolating errors from the mic loop."""
    try:
        keyboard.execute(command)
    except Exception as exc:
        print(f"  [VOICE][ERROR] Keyboard execution failed for {command!r} ({type(exc).__name__}: {exc})")
        traceback.print_exc()
        return False

    if on_command:
        try:
            on_command(command)
        except Exception as exc:
            print(f"  [VOICE][ERROR] on_command callback failed for {command!r} ({type(exc).__name__}: {exc})")
            traceback.print_exc()
    return True


def _dispatch(
    text: str,
    last_command_time: dict[str, float],
    on_command: Optional[Callable[[str], None]],
) -> bool:
    """
    Normalize *text* and match exact supported commands ('next', 'back'),
    apply 1.5 s debounce, then fire keyboard.execute() and *on_command*.

    Returns True if a command was dispatched, False if suppressed or not found.
    Exposed at module level so unit tests can drive it directly.
    """
    normalized = _clean(text)
    command = _KEYWORD_MAP.get(normalized)
    if command is None:
        return False

    now = time.time()
    # Default sentinel is (now - cooldown) so the very first call always passes.
    since = now - last_command_time.get(command, now - _COMMAND_COOLDOWN_S)
    if since < _COMMAND_COOLDOWN_S:
        print("  [VOICE] Ignored (debouncing)")
        return False
    last_command_time[command] = now
    print(f"  [VOICE] Command detected: {normalized.upper()}")
    return _fire_command(command, on_command)


def _worker(cfg: Config, on_command: Optional[Callable[[str], None]]) -> None:
    """Background thread body: load model → open mic → transcribe → dispatch."""
    import numpy as np
    import sounddevice as sd
    from faster_whisper import WhisperModel

    # ── Load Whisper model ─────────────────────────────────────────────────────
    try:
        model = WhisperModel(cfg.model_path, device="cpu", compute_type="int8", cpu_threads=4)
        print(f"  [VOICE] Whisper model '{cfg.model_path}' loaded.")
    except Exception as exc:
        print(f"  [VOICE][ERROR] Failed to load Whisper model: {exc}")
        return

    # ── Audio queue filled by the sounddevice callback ─────────────────────────
    audio_q: _queue.Queue[np.ndarray] = _queue.Queue()

    def _audio_callback(
        indata: np.ndarray, frames: int, time_info, status
    ) -> None:
        if status:
            print(f"  [VOICE][WARN] {status}")
        audio_q.put(indata[:, 0].copy())  # mono: channel 0, shape (BLOCK_SAMPLES,)

    # ── Open microphone stream ─────────────────────────────────────────────────
    try:
        stream = sd.InputStream(
            samplerate=_SAMPLE_RATE,
            channels=1,
            dtype="float32",
            blocksize=_BLOCK_SAMPLES,
            callback=_audio_callback,
        )
    except Exception as exc:
        print(f"  [VOICE][ERROR] Failed to open audio stream ({type(exc).__name__}: {exc})")
        traceback.print_exc()
        print(
            "  [WARNING] Microphone unavailable or access denied. "
            "Voice mode disabled. Web remote remains fully functional."
        )
        return

    buffer: list[np.ndarray] = []
    last_command_time: dict[str, float] = {}
    is_awake: bool = False        # only relevant when cfg.wake_word is True
    last_wake_time: float = 0.0

    if cfg.wake_word:
        print("  [VOICE] Wake-word mode ON — say 'ON' to activate, 'OFF' to deactivate.")
    else:
        print("  [VOICE] Listening... (say: next, back)")

    try:
        with stream:
            while True:
                try:
                    block = audio_q.get(timeout=1.0)
                except _queue.Empty:
                    continue

                buffer.append(block)
                if len(buffer) < _WINDOW_BLOCKS:
                    continue

                # Concatenate the current window and slide forward by STEP_BLOCKS
                audio = np.concatenate(buffer[:_WINDOW_BLOCKS])
                buffer = buffer[_STEP_BLOCKS:]

                try:
                    segments, _ = model.transcribe(
                        audio,
                        language="en",
                        beam_size=1,
                        vad_filter=True,
                        vad_parameters={"min_silence_duration_ms": 300},
                        without_timestamps=True,
                        condition_on_previous_text=False,
                    )
                    text = _clean(" ".join(seg.text for seg in segments))
                except Exception as exc:
                    print(f"  [VOICE][ERROR] Transcription failed ({type(exc).__name__}: {exc})")
                    traceback.print_exc()
                    continue

                if not text:
                    continue

                print(f'  [VOICE] Heard: "{text}"')

                # ── Wake-word gate (FR-04-WW) ──────────────────────────────
                if cfg.wake_word:
                    if not is_awake:
                        if _WAKE_RE.search(text):
                            is_awake = True
                            last_wake_time = time.time()
                            print("  [VOICE] ON — listening for commands. Say 'OFF' to stop.")
                        continue  # no dispatch while sleeping

                    # Currently awake — check for explicit OFF
                    if _SLEEP_RE.search(text):
                        is_awake = False
                        print("  [VOICE] OFF — sleeping. Say 'ON' to activate.")
                        continue

                    # Idle timeout safety net
                    now = time.time()
                    if now - last_wake_time > _WAKE_TIMEOUT_S:
                        is_awake = False
                        print("  [VOICE] Timed out — sleeping. Say 'ON' to activate.")
                        continue

                    last_wake_time = time.time()
                # ── End wake-word gate ──────────────────────────────────────

                try:
                    _dispatch(text, last_command_time, on_command)
                except Exception as exc:
                    print(f"  [VOICE][ERROR] Command dispatch failed ({type(exc).__name__}: {exc})")
                    traceback.print_exc()
    except Exception as exc:
        print(f"  [VOICE][ERROR] Audio stream terminated ({type(exc).__name__}: {exc})")
        traceback.print_exc()
        print(
            "  [WARNING] Microphone unavailable or access denied. "
            "Voice mode disabled. Web remote remains fully functional."
        )


def start_listening(
    cfg: Config,
    on_command: Optional[Callable[[str], None]] = None,
) -> threading.Thread:
    """
    Start the voice recognition loop in a daemon thread.

    *on_command* is called with the matched command string after the key is
    pressed.  Pass server.broadcast_voice_event here from main.py.
    Returns the thread so the caller can join or monitor it.
    """
    t = threading.Thread(
        target=_worker,
        args=(cfg, on_command),
        daemon=True,
        name="voice-worker",
    )
    t.start()
    return t
