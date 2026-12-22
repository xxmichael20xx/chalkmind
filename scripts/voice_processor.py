r"""Local real-voice cleanup + word-level timestamp extractor for Chalk Mind.

Processes raw mic/phone recordings via FFmpeg into warm, crisp broadcast-ready
narration (-14 LUFS) and optionally extracts monotonic word timestamps using
faster-whisper for exact karaoke subtitle sync.

Usage:
  .\.venv\Scripts\python.exe scripts\voice_processor.py --input raw.m4a --out clean.wav --transcribe
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
from pathlib import Path
from typing import Any

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

_WHISPER_CACHE: dict[tuple[str, str], Any] = {}


def build_filter_chain(preset: str = "chalk-mind", pitch_semitones: float = 0.0, trim_silence: bool = True) -> str:
    """Build deterministic FFmpeg audio filter chain for clean spoken narration."""
    filters: list[str] = ["aformat=sample_fmts=fltp:channel_layouts=mono:sample_rates=48000"]

    if trim_silence:
        # Soft threshold keeps breathy consonant onsets (s/f/h) intact
        filters.extend(
            [
                "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.08",
                "areverse",
                "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.10",
                "areverse",
            ]
        )

    filters.extend(
        [
            "highpass=f=80",
            "afftdn=nf=-25:tn=1",
            "agate=threshold=0.012:ratio=2:attack=15:release=120",
        ]
    )

    if preset == "chalk-mind":
        filters.extend(
            [
                "equalizer=f=160:t=q:w=1.2:g=2.5",
                "equalizer=f=320:t=q:w=1.4:g=-2.0",
                "equalizer=f=3400:t=q:w=1.5:g=2.5",
                "deesser=i=0.4:m=0.5:f=0.5",
            ]
        )
    else:
        raise ValueError(f"Unknown voice preset: {preset}")

    if abs(pitch_semitones) > 0.01:
        ratio = 2.0 ** (pitch_semitones / 12.0)
        filters.append(f"rubberband=pitch={ratio:.5f}:formant=preserved")

    filters.extend(
        [
            "acompressor=threshold=-18dB:ratio=3:attack=8:release=100:makeup=2",
            "loudnorm=I=-14:TP=-1.5:LRA=9",
            "alimiter=limit=0.95",
        ]
    )
    return ",".join(filters)


def process_voice_audio(
    src_path: Path,
    dst_wav: Path,
    preset: str = "chalk-mind",
    pitch_semitones: float = 0.0,
    trim_silence: bool = True,
) -> Path:
    """Clean, EQ, compress, and loudness-normalize a raw voice recording to 44.1kHz WAV."""
    if not src_path.exists():
        raise FileNotFoundError(f"Input audio not found: {src_path}")
    dst_wav.parent.mkdir(parents=True, exist_ok=True)

    af = build_filter_chain(preset=preset, pitch_semitones=pitch_semitones, trim_silence=trim_silence)
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(src_path),
        "-af",
        af,
        "-ar",
        "44100",
        "-ac",
        "2",
        "-c:a",
        "pcm_s16le",
        str(dst_wav),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0 or not dst_wav.exists() or dst_wav.stat().st_size == 0:
        raise RuntimeError(f"FFmpeg voice processing failed: {proc.stderr[-600:]}")
    return dst_wav


def _load_whisper_model(model_size: str) -> Any:
    """Load and cache faster-whisper model (CPU int8 by default for reliable Windows portability)."""
    key = (model_size, "cpu")
    if key not in _WHISPER_CACHE:
        from faster_whisper import WhisperModel

        _WHISPER_CACHE[key] = WhisperModel(model_size, device="cpu", compute_type="int8")
    return _WHISPER_CACHE[key]


def _decode_audio_16k(audio_path: Path) -> Any:
    """Decode audio to 16kHz mono float32 via FFmpeg (bypasses PyAV metadata_errors breakage)."""
    import numpy as np

    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-i",
        str(audio_path),
        "-f",
        "f32le",
        "-ac",
        "1",
        "-ar",
        "16000",
        "pipe:1",
    ]
    proc = subprocess.run(cmd, capture_output=True)
    if proc.returncode != 0 or not proc.stdout:
        raise RuntimeError(f"FFmpeg 16kHz decode failed: {proc.stderr.decode('utf-8', errors='ignore')[-400:]}")
    return np.frombuffer(proc.stdout, dtype=np.float32).copy()


def extract_word_timestamps(
    audio_path: Path,
    expected_text: str | None = None,
    model_size: str = "base.en",
) -> list[dict[str, Any]]:
    """Extract strictly monotonic word-level timestamps matching render_short.py's schema."""
    model = _load_whisper_model(model_size)
    audio_16k = _decode_audio_16k(audio_path)
    segments, _ = model.transcribe(
        audio_16k,
        language="en",
        word_timestamps=True,
        vad_filter=True,
        initial_prompt=expected_text.strip() if expected_text else None,
    )

    words: list[dict[str, Any]] = []
    prev_end = 0.0
    for seg in segments:
        for w in seg.words or []:
            raw = w.word
            text = raw.strip()
            if not text:
                continue
            start = max(prev_end, float(w.start))
            end = max(start + 0.04, float(w.end))
            # Merge sub-word suffixes like "%", "-second", "'s", or bare punctuation onto previous word
            if words and (not raw.startswith(" ") or text[0] in "%-.,!?;:'’"):
                words[-1]["text"] += text
                words[-1]["end"] = round(end, 3)
            else:
                words.append({"text": text, "start": round(start, 3), "end": round(end, 3)})
            prev_end = end
    return words


def convert_with_rvc(
    src_path: Path,
    dst_wav: Path,
    model_path: Path,
    index_path: Path | None = None,
    applio_dir: Path = Path(r"C:\Applio"),
    pitch_shift: int = 0,
    index_rate: float = 0.65,
    protect: float = 0.33,
    f0_method: str = "rmvpe",
) -> Path:
    """Run 1:1 duration-preserving Applio RVC v2 voice conversion (preserves TTS word timings)."""
    if not src_path.exists():
        raise FileNotFoundError(f"Source audio not found: {src_path}")
    if not model_path.exists():
        raise FileNotFoundError(f"RVC model not found: {model_path}")
    py_bin = applio_dir / "env" / "python.exe"
    core_py = applio_dir / "core.py"
    if not py_bin.exists() or not core_py.exists():
        raise FileNotFoundError(f"Applio not found at {applio_dir}")

    dst_wav.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(py_bin),
        str(core_py),
        "infer",
        "--input-path",
        str(src_path.resolve()),
        "--output-path",
        str(dst_wav.resolve()),
        "--pth-path",
        str(model_path.resolve()),
        "--index-path",
        str(index_path.resolve()) if index_path and index_path.exists() else "",
        "--pitch",
        str(int(pitch_shift)),
        "--index-rate",
        str(float(index_rate)),
        "--protect",
        str(float(protect)),
        "--f0-method",
        f0_method,
        "--export-format",
        "WAV",
    ]
    proc = subprocess.run(cmd, cwd=str(applio_dir), capture_output=True, text=True)
    if proc.returncode != 0 or not dst_wav.exists() or dst_wav.stat().st_size == 0:
        raise RuntimeError(f"Applio RVC infer failed ({proc.returncode}): {proc.stderr[-600:]}")
    return dst_wav


def measure_loudness(audio_path: Path) -> dict[str, Any]:
    """Run FFmpeg ebur128 summary to confirm -14 LUFS target."""
    cmd = [
        "ffmpeg",
        "-i",
        str(audio_path),
        "-af",
        "ebur128=framelog=quiet",
        "-f",
        "null",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    summary: dict[str, Any] = {}
    for line in proc.stderr.splitlines():
        s = line.strip()
        if s.startswith("I:") and "LUFS" in s:
            summary["integrated_lufs"] = s.split(":", 1)[1].strip()
        elif s.startswith("LRA:") and "LU" in s:
            summary["lra"] = s.split(":", 1)[1].strip()
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Process raw voice audio for Chalk Mind.")
    parser.add_argument("--input", required=True, help="Raw input audio (.wav, .m4a, .mp3)")
    parser.add_argument("--out", required=True, help="Output processed .wav path")
    parser.add_argument("--preset", default="chalk-mind", choices=["chalk-mind"])
    parser.add_argument("--pitch", type=float, default=0.0, help="Optional semitone shift (e.g. -1.0)")
    parser.add_argument("--no-trim", action="store_true", help="Disable leading/trailing silence trim")
    parser.add_argument("--transcribe", action="store_true", help="Print faster-whisper word timestamps JSON")
    parser.add_argument("--text", default=None, help="Expected script text to guide transcription")
    parser.add_argument("--model", default="base.en", help="faster-whisper model size")
    args = parser.parse_args()

    out_wav = process_voice_audio(
        Path(args.input).resolve(),
        Path(args.out).resolve(),
        preset=args.preset,
        pitch_semitones=args.pitch,
        trim_silence=not args.no_trim,
    )
    payload: dict[str, Any] = {
        "output": str(out_wav),
        "size_bytes": out_wav.stat().st_size,
        "preset": args.preset,
        "pitch_semitones": args.pitch,
        "loudness": measure_loudness(out_wav),
    }
    if args.transcribe:
        payload["words"] = extract_word_timestamps(out_wav, expected_text=args.text, model_size=args.model)
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
