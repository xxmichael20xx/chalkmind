r"""Prepare clean 40kHz mono RVC v2 training dataset from raw voice block recordings.

Uses RVC-safe minimal processing ONLY (highpass 70Hz + linear peak leveling to -2dB)
so natural vocal air, breath, and timbre are preserved without EQ/compression artifacts.
Slices on natural pauses into 4-11s clips and packages a ready-to-upload zip.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import zipfile
from pathlib import Path
from typing import Any


def ffprobe_duration(path: Path) -> float:
    proc = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(proc.stdout.strip())


def detect_max_volume_db(path: Path) -> float:
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True,
        text=True,
    )
    m = re.search(r"max_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", proc.stderr)
    return float(m.group(1)) if m else -3.0


def clean_block_to_wav(src: Path, dst: Path, sample_rate: int = 40000, target_peak_db: float = -1.5) -> float:
    # Highpass FIRST so phase shift cannot push peaks above target headroom
    tmp = dst.with_suffix(".tmp.wav")
    af_hp = f"aformat=sample_fmts=fltp:channel_layouts=mono:sample_rates={sample_rate},highpass=f=70"
    subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-i", str(src), "-af", af_hp, "-c:a", "pcm_f32le", str(tmp)],
        check=True,
        capture_output=True,
        text=True,
    )
    max_db = detect_max_volume_db(tmp)
    gain_db = max(-6.0, min(12.0, target_peak_db - max_db))
    subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-i", str(tmp), "-af", f"volume={gain_db:.2f}dB", "-c:a", "pcm_s16le", str(dst)],
        check=True,
        capture_output=True,
        text=True,
    )
    tmp.unlink(missing_ok=True)
    return gain_db


def detect_silences(wav_path: Path, noise_db: float = -42.0, min_dur: float = 0.35) -> list[tuple[float, float]]:
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(wav_path), "-af", f"silencedetect=n={noise_db}dB:d={min_dur}", "-f", "null", "-"],
        capture_output=True,
        text=True,
    )
    silences: list[tuple[float, float]] = []
    cur_start: float | None = None
    for line in proc.stderr.splitlines():
        ms = re.search(r"silence_start:\s*(\d+(?:\.\d+)?)", line)
        me = re.search(r"silence_end:\s*(\d+(?:\.\d+)?)", line)
        if ms:
            cur_start = float(ms.group(1))
        elif me and cur_start is not None:
            silences.append((cur_start, float(me.group(1))))
            cur_start = None
    return silences


def build_speech_segments(
    duration: float,
    silences: list[tuple[float, float]],
    min_clip: float = 3.5,
    max_clip: float = 11.0,
    pad: float = 0.08,
) -> list[tuple[float, float]]:
    # Invert silences into speech spans
    spans: list[tuple[float, float]] = []
    cursor = 0.0
    for s_start, s_end in silences:
        if s_start - cursor > 0.25:
            spans.append((max(0.0, cursor - pad), min(duration, s_start + pad)))
        cursor = s_end
    if duration - cursor > 0.25:
        spans.append((max(0.0, cursor - pad), duration))

    # Merge neighboring short spans into ideal 4-10.5s RVC training chunks
    merged: list[tuple[float, float]] = []
    for start, end in spans:
        if not merged:
            merged.append((start, end))
            continue
        prev_s, prev_e = merged[-1]
        if end - prev_s <= max_clip:
            merged[-1] = (prev_s, end)
        else:
            merged.append((start, end))

    # Second pass: filter out ultra-short trailing fragments (< min_clip if isolated, keep >= 2.0s)
    result: list[tuple[float, float]] = []
    for s, e in merged:
        if e - s < 2.0:
            if result and e - result[-1][0] <= 12.5:
                result[-1] = (result[-1][0], e)
            continue
        # Split rare long span (> 12.5s) evenly so VRAM stays happy
        if e - s > 12.5:
            n_parts = int((e - s) // 9.0) + 1
            step = (e - s) / n_parts
            for i in range(n_parts):
                result.append((round(s + i * step, 3), round(s + (i + 1) * step, 3)))
        else:
            result.append((round(s, 3), round(e, 3)))
    return result


def slice_wav(src_wav: Path, dst_wav: Path, start: float, end: float, sample_rate: int = 40000) -> None:
    dur = end - start
    fade_out_st = max(0.0, dur - 0.025)
    af = f"afade=t=in:st=0:d=0.02,afade=t=out:st={fade_out_st:.3f}:d=0.025"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-ss",
            f"{start:.3f}",
            "-to",
            f"{end:.3f}",
            "-i",
            str(src_wav),
            "-af",
            af,
            "-ar",
            str(sample_rate),
            "-ac",
            "1",
            "-c:a",
            "pcm_s16le",
            str(dst_wav),
        ],
        check=True,
        capture_output=True,
        text=True,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare RVC v2 40kHz mono dataset from raw recordings.")
    parser.add_argument("--inputs", nargs="+", required=True, help="Input audio files in order")
    parser.add_argument("--out-dir", required=True, help="Output dataset directory")
    parser.add_argument("--sample-rate", type=int, default=40000)
    args = parser.parse_args()

    out_dir = Path(args.out_dir).resolve()
    blocks_dir = out_dir / "blocks_clean"
    clips_dir = out_dir / "clips"
    for d in (out_dir, blocks_dir, clips_dir):
        d.mkdir(parents=True, exist_ok=True)
    # Clear old clips so reruns stay clean
    for old in clips_dir.glob("*.wav"):
        old.unlink()

    clean_blocks: list[Path] = []
    block_stats: list[dict[str, Any]] = []
    clip_idx = 1
    clip_durations: list[float] = []

    for b_idx, raw in enumerate(args.inputs, start=1):
        src = Path(raw).resolve()
        if not src.exists():
            raise FileNotFoundError(f"Missing input block: {src}")
        block_wav = blocks_dir / f"block_{b_idx:02d}_40k.wav"
        gain_db = clean_block_to_wav(src, block_wav, sample_rate=args.sample_rate)
        dur = ffprobe_duration(block_wav)
        silences = detect_silences(block_wav)
        segments = build_speech_segments(dur, silences)
        for s, e in segments:
            clip_path = clips_dir / f"mike_{clip_idx:03d}.wav"
            slice_wav(block_wav, clip_path, s, e, sample_rate=args.sample_rate)
            clip_durations.append(round(e - s, 3))
            clip_idx += 1
        clean_blocks.append(block_wav)
        block_stats.append(
            {
                "block": b_idx,
                "source": str(src),
                "duration_s": round(dur, 2),
                "gain_db": round(gain_db, 2),
                "clips": len(segments),
            }
        )

    # Concat clean full track (convenient 1-file upload option for Applio/Colab)
    clist = out_dir / "_concat.txt"
    clist.write_text("\n".join(f"file '{p.as_posix()}'" for p in clean_blocks) + "\n", encoding="utf-8")
    full_wav = out_dir / "mike_full_clean_40k.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-hide_banner", "-f", "concat", "-safe", "0", "-i", str(clist), "-c", "copy", str(full_wav)],
        check=True,
        capture_output=True,
        text=True,
    )
    clist.unlink(missing_ok=True)

    # Zip clips for 1-click Colab upload
    zip_path = out_dir / "mike_rvc_dataset.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for clip in sorted(clips_dir.glob("*.wav")):
            zf.write(clip, arcname=clip.name)

    total_clip_s = sum(clip_durations)
    manifest = {
        "sample_rate": args.sample_rate,
        "channels": 1,
        "blocks": block_stats,
        "clip_count": len(clip_durations),
        "total_clip_seconds": round(total_clip_s, 2),
        "total_clip_minutes": round(total_clip_s / 60.0, 2),
        "min_clip_s": min(clip_durations) if clip_durations else 0,
        "max_clip_s": max(clip_durations) if clip_durations else 0,
        "avg_clip_s": round(total_clip_s / len(clip_durations), 2) if clip_durations else 0,
        "full_wav": str(full_wav),
        "dataset_zip": str(zip_path),
        "zip_size_mb": round(zip_path.stat().st_size / (1024 * 1024), 2),
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
