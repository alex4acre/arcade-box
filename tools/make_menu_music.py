#!/usr/bin/env python3
"""Writes arcadebox/menu.ogg, the music in the menu. Change the notes and run it again.

Needs numpy and soundfile (pip install numpy soundfile). The Pi only plays the result.
"""
import sys
from pathlib import Path

import numpy as np

RATE, BPM = 44100, 138
STEP = 60 / BPM / 4         # a sixteenth note, in seconds
NAMES = {"C": 0, "C#": 1, "D": 2, "D#": 3, "E": 4, "F": 5, "F#": 6, "G": 7, "G#": 8, "A": 9, "A#": 10, "B": 11}
CHORDS = {"Am": "A C E", "F": "F A C", "C": "C E G", "G": "G B D", "E": "E G# B"}

# Each bar: the chord, and the melody as note:eighths. A bar has 8 eighths.
HERO = """
Am  A4:3 B4:1 C5:2 E5:2
F   F5:3 E5:1 C5:4
C   G4:2 C5:2 E5:3 D5:1
G   D5:4 B4:2 G4:2
Am  A4:3 B4:1 C5:2 E5:2
F   A5:3 G5:1 F5:2 C5:2
G   G5:3 F5:1 D5:2 B4:2
E   E5:2 B4:2 G#4:2 B4:2
"""
CHARGE = """
F   A5:4 C6:4
G   B5:3 A5:1 G5:4
Am  E5:3 A5:3 E5:2
Am  C6:3 B5:1 A5:4
F   F5:2 A5:2 C6:2 A5:2
G   B5:3 D6:1 B5:4
C   C6:3 G5:1 E5:4
E   G#5:4 B5:2 E5:2
"""
# (notes, drums, second voice)
PARTS = [(HERO, False, False), (HERO, True, False), (CHARGE, True, True), (HERO, True, True)]


def pitch(note):
    return 440 * 2 ** ((NAMES[note[:-1]] - 9) / 12 + int(note[-1]) - 4)


def pulse(freq, seconds, duty):
    """The square sound of old consoles, without the overtones that would crackle."""
    t = np.arange(int(seconds * RATE)) / RATE
    wave = np.zeros(len(t))
    for n in range(1, min(40, int(9000 / freq)) + 1):
        wave += np.sin(np.pi * n * duty) / n * np.cos(2 * np.pi * n * freq * t)
    return wave * 0.6


def triangle(freq, seconds):
    phase = (np.arange(int(seconds * RATE)) * freq / RATE) % 1
    return np.round((4 * np.abs(phase - 0.5) - 1) * 7.5) / 7.5     # in 16 steps, like the NES


def shaped(wave, attack=0.004, fade=0.03, decay=0.0):
    t = np.arange(len(wave)) / RATE
    level = np.minimum(1, t / attack) * np.minimum(1, (len(wave) / RATE - t) / fade)
    return wave * np.clip(level, 0, 1) * np.exp(-decay * t)


def main():
    bars = [(line.split()[0], line.split()[1:], drums, second)
            for notes, drums, second in PARTS for line in notes.strip().splitlines()]
    mix = np.zeros(int(round(len(bars) * 16 * STEP * RATE)))
    noise = np.random.default_rng(8).uniform(-1, 1, RATE)

    def add(at, wave, volume):      # past the end goes to the start, so it loops without a gap
        start = int(at * STEP * RATE)
        np.add.at(mix, (start + np.arange(len(wave))) % len(mix), wave * volume)

    for b, (chord, melody, drums, second) in enumerate(bars):
        at, tones = b * 16, CHORDS[chord].split()
        spot = 0
        for note in melody:
            name, long = note.split(":")
            long = int(long) * 2
            for echo, volume in ((0, 0.30), (3, 0.09), (6, 0.04)):
                add(at + spot + echo, shaped(pulse(pitch(name), long * STEP * 0.94, 0.25), decay=1.2), volume)
            if second:              # the chord's tone just below
                below = max((t + str(o) for t in tones for o in (3, 4, 5) if pitch(t + str(o)) < pitch(name) * 0.95), key=pitch)
                add(at + spot, shaped(pulse(pitch(below), long * STEP * 0.94, 0.5), decay=1.5), 0.12)
            spot += long
        assert spot == 16, f"bar {b + 1} has {spot / 2} eighths"
        for beat in range(4):       # a galloping bass
            for s, long in ((0, 2), (2, 1), (3, 1)):
                octave = 3 if beat == 3 and s == 3 else 2
                add(at + beat * 4 + s, shaped(triangle(pitch(tones[0] + str(octave)), long * STEP * 0.9)), 0.34)
        for s in range(16):         # quick broken chords
            name = (tones + [tones[1]])[s % 4]
            add(at + s, shaped(pulse(pitch(name + "4"), STEP * 0.8, 0.125), decay=14), 0.10)
        if drums:
            for s in (0, 8, 10):
                t = np.arange(int(0.14 * RATE)) / RATE
                add(at + s, np.sin(2 * np.pi * (45 * t + 9 * (1 - np.exp(-t * 30)))) * np.exp(-t * 22), 0.55)
            for s in (4, 12) + ((14, 15) if b % 8 == 7 else ()):
                add(at + s, shaped(noise[:int(0.13 * RATE)], decay=26), 0.20)
            for s in range(0, 16, 2):
                hiss = np.diff(noise[:int(0.03 * RATE)])
                add(at + s, shaped(hiss, attack=0.001, fade=0.01, decay=90), 0.07)
    mix = np.tanh(mix / np.abs(mix).max() * 1.6) * 0.8

    import soundfile
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "arcadebox" / "menu.ogg"
    with soundfile.SoundFile(out, "w", RATE, 1, format="OGG", subtype="VORBIS") as f:
        for i in range(0, len(mix), RATE):
            f.write(mix[i:i + RATE])
    print(f"{out}: {len(mix) / RATE:.1f} seconds, {out.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
