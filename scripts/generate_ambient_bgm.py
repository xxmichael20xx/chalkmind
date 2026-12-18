"""Generate 100% copyright-free warm ambient BGM loops into assets/music/.

Uses pure Python stdlib synthesis + FFmpeg low-pass/reverb mastering so tracks
sit gently under voiceover without competing with speech frequencies.
"""

from __future__ import annotations

import math
import struct
import subprocess
import wave
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
MUSIC_DIR = ROOT_DIR / "assets" / "music"
SR = 44100


def write_wav(path: Path, left: list[float], right: list[float]) -> None:
    peak = max(max(abs(x) for x in left), max(abs(x) for x in right), 1e-6)
    scale = 0.85 / peak
    buf = bytearray()
    for l_val, r_val in zip(left, right):
        li = max(-32767, min(32767, int(l_val * scale * 32767)))
        ri = max(-32767, min(32767, int(r_val * scale * 32767)))
        buf.extend(struct.pack("<hh", li, ri))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(bytes(buf))


def synth_warm_pad(chords: list[list[float]], chord_sec: float, pluck: bool = False) -> tuple[list[float], list[float]]:
    total_sec = len(chords) * chord_sec
    n_samples = int(total_sec * SR)
    left = [0.0] * n_samples
    right = [0.0] * n_samples
    chord_samples = int(chord_sec * SR)

    for c_idx, freqs in enumerate(chords):
        start = c_idx * chord_samples
        for i in range(chord_samples):
            idx = start + i
            if idx >= n_samples:
                break
            t_local = i / SR
            t_global = idx / SR

            # Smooth crossfade envelope per chord (no clicks)
            fade_in = min(1.0, t_local / 1.4)
            fade_out = min(1.0, (chord_sec - t_local) / 1.4)
            env = math.sin(fade_in * math.pi * 0.5) * math.sin(fade_out * math.pi * 0.5)

            l_acc = 0.0
            r_acc = 0.0
            for n_i, f in enumerate(freqs):
                detune = 1.0 + (0.0022 if n_i % 2 == 0 else -0.0022)
                w1 = math.sin(2.0 * math.pi * f * t_global)
                w2 = math.sin(2.0 * math.pi * (f * detune) * t_global)
                w3 = 0.25 * math.sin(2.0 * math.pi * (f * 2.0) * t_global)
                l_acc += (w1 + 0.5 * w2 + w3) * (0.7 if n_i % 2 == 0 else 0.45)
                r_acc += (0.5 * w1 + w2 + w3) * (0.45 if n_i % 2 == 0 else 0.7)

            # Optional soft felt-piano arpeggio pulse for curiosity vibe
            if pluck:
                beat_len = 1.0
                beat_idx = int(t_local // beat_len)
                bt = t_local - beat_idx * beat_len
                pf = freqs[beat_idx % len(freqs)] * 2.0
                p_env = math.exp(-bt * 4.2) * min(1.0, bt / 0.015)
                p_sig = 0.35 * p_env * (math.sin(2.0 * math.pi * pf * bt) + 0.2 * math.sin(4.0 * math.pi * pf * bt))
                pan = 0.65 if beat_idx % 2 == 0 else 0.35
                l_acc += p_sig * pan
                r_acc += p_sig * (1.0 - pan)

            # Gentle breathing LFO
            lfo = 0.90 + 0.10 * math.sin(2.0 * math.pi * 0.125 * t_global)
            left[idx] = l_acc * env * lfo
            right[idx] = r_acc * env * lfo

    return left, right


def master_to_mp3(wav_path: Path, mp3_path: Path) -> None:
    # Warm low-pass at 1900Hz + subtle stereo echo/reverb + loudness normalisation
    af = "lowpass=f=1900,aecho=0.8:0.7:60|95:0.25|0.18,dynaudnorm=f=250:g=15"
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(wav_path),
        "-af",
        af,
        "-c:a",
        "libmp3lame",
        "-b:a",
        "192k",
        str(mp3_path),
    ]
    subprocess.run(cmd, check=True, capture_output=True, text=True)


def main() -> int:
    MUSIC_DIR.mkdir(parents=True, exist_ok=True)

    tracks = [
        (
            "chalk_ambient_warm",
            [
                [130.81, 196.00, 246.94, 293.66],  # Cmaj9
                [110.00, 164.81, 220.00, 246.94],  # Am9
                [174.61, 220.00, 261.63, 329.63],  # Fmaj7
                [196.00, 246.94, 293.66, 329.63],  # G6
            ],
            8.0,
            False,
        ),
        (
            "chalk_curiosity_pulse",
            [
                [146.83, 220.00, 261.63, 329.63],  # Dm9
                [116.54, 174.61, 220.00, 293.66],  # Bbmaj7
                [174.61, 220.00, 261.63, 329.63],  # Fmaj7
                [130.81, 196.00, 261.63, 329.63],  # Cmaj
            ],
            8.0,
            True,
        ),
    ]

    for name, chords, chord_sec, pluck in tracks:
        tmp_wav = MUSIC_DIR / f"_{name}.wav"
        out_mp3 = MUSIC_DIR / f"{name}.mp3"
        l_ch, r_ch = synth_warm_pad(chords, chord_sec=chord_sec, pluck=pluck)
        write_wav(tmp_wav, l_ch, r_ch)
        master_to_mp3(tmp_wav, out_mp3)
        tmp_wav.unlink(missing_ok=True)
        print(f"GENERATED: {out_mp3}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
