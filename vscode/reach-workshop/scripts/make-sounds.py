"""Writes the extension's sound cues to media/sounds: low, quiet, soft tones (no chimes).

    python scripts/make-sounds.py

built.wav     one soft low tone: a build finished.
reloaded.wav  two soft taps of that tone: a build or gametype was sent to MCC's hot reload folder.
failed.wav    one lower, slightly longer tone: a build failed.
"""
import math
import struct
import wave
from pathlib import Path

RATE = 44100
OUT = Path(__file__).resolve().parent.parent / "media" / "sounds"


def note(freq, start, length, volume):
    """(start, samples) of one soft note: a gentle attack, then a smooth fade, nearly a pure sine."""
    n = int(RATE * length)
    out = []
    for i in range(n):
        t = i / RATE
        attack = min(1.0, t / 0.018)
        decay = math.exp(-t * 7.0)
        tail = min(1.0, (n - i) / (RATE * 0.03))  # no click at the end
        s = math.sin(2 * math.pi * freq * t) + 0.06 * math.sin(2 * math.pi * freq * 2 * t)
        out.append(s * attack * decay * tail * volume)
    return int(RATE * start), out


def write(name, notes, total):
    buf = [0.0] * int(RATE * total)
    for freq, start, length, volume in notes:
        at, samples = note(freq, start, length, volume)
        for i, v in enumerate(samples):
            if at + i < len(buf):
                buf[at + i] += v
    OUT.mkdir(parents=True, exist_ok=True)
    with wave.open(str(OUT / name), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, v)) * 32767)) for v in buf))


A3, E4 = 220.0, 329.63
write("built.wav", [(E4, 0.0, 0.35, 0.11)], 0.4)
write("reloaded.wav", [(E4, 0.0, 0.16, 0.10), (E4, 0.14, 0.35, 0.10)], 0.52)
write("failed.wav", [(A3, 0.0, 0.45, 0.14)], 0.5)
print("wrote", ", ".join(sorted(p.name for p in OUT.glob("*.wav"))))
