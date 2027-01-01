"""Zero-Spend Local Video Factory (edge-tts + Sub-Pixel Ken Burns + Locked Karaoke ASS).

Takes a scene-by-scene plan JSON + verified 9:16 frames and produces:
  - video.mp4 (1080x1920, 30fps, H.264/AAC, sub-pixel smooth Ken Burns, Y-locked captions)
  - cover.png (best frame cropped to 1080x1920)
  - caption.txt (platform-ready title, caption, hashtags)
  - subtitles.ass (editable karaoke subtitle script)
  - manifest.json (verified metadata + pending_approval status)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

import edge_tts
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

ROOT_DIR = Path(__file__).resolve().parent.parent
OUTPUT_DIR = ROOT_DIR / "output"
WIDTH = 1080
HEIGHT = 1920
FPS = 30
SCENE_PAUSE_SEC = 0.18


def format_ass_time(seconds: float) -> str:
    cs_total = max(0, int(round(seconds * 100)))
    hours, rem = divmod(cs_total, 360000)
    minutes, rem = divmod(rem, 6000)
    secs, cs = divmod(rem, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{cs:02d}"


def escape_ass_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def ffprobe_duration(media_path: Path) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(media_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return float(proc.stdout.strip())


def ffprobe_stream_info(video_path: Path) -> dict[str, Any]:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height,codec_name:format=duration,size",
        "-of",
        "json",
        str(video_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return json.loads(proc.stdout)


def format_spoken_for_tts(text: str) -> str:
    """Recap Runic v3.0 breath pause fix: convert spoken em/en-dashes into full-stop pauses (~520ms vs ~89ms)."""
    cleaned = re.sub(r"\s*[—–]\s*", ". ", text or "")
    cleaned = re.sub(r"\.\s*\.", ".", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def align_punctuation_to_words(scene_text: str, raw_words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Restore original script punctuation onto Edge-TTS WordBoundary tokens for clean clause/sentence breaks."""
    if not raw_words or not scene_text:
        return raw_words
    sorted_words = sorted(raw_words, key=lambda w: w["start"])
    cursor = 0
    aligned: list[dict[str, Any]] = []
    text_len = len(scene_text)
    for w in sorted_words:
        tok = w["text"]
        clean_tok = re.sub(r"[^a-zA-Z0-9]", "", tok).lower()
        found = -1
        if clean_tok:
            limit = min(text_len, cursor + 80)
            for c in range(cursor, limit):
                if not scene_text[c].isalnum():
                    continue
                cand = re.sub(r"[^a-zA-Z0-9]", "", scene_text[c : c + len(tok) + 4]).lower()
                if cand.startswith(clean_tok):
                    found = c
                    break
        if found != -1:
            end_i = found
            matched_alnum = 0
            while end_i < text_len and matched_alnum < len(clean_tok):
                if scene_text[end_i].isalnum():
                    matched_alnum += 1
                end_i += 1
            while end_i < text_len and scene_text[end_i] in ",.?!;:—\"'’)]%":
                end_i += 1
            aligned.append({"text": scene_text[found:end_i].strip() or tok, "start": w["start"], "end": w["end"]})
            cursor = end_i
        else:
            aligned.append({"text": tok, "start": w["start"], "end": w["end"]})
    return aligned


def slice_audio_segment(src_path: Path, dst_path: Path, start_s: float, end_s: float) -> float:
    """Slice exact millisecond window [start_s, end_s] from audio to clean 48kHz stereo MP3."""
    safe_start = max(0.0, float(start_s))
    safe_dur = max(0.08, float(end_s) - safe_start)
    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-ss",
        f"{safe_start:.3f}",
        "-t",
        f"{safe_dur:.3f}",
        "-i",
        str(src_path),
        "-c:a",
        "libmp3lame",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-b:a",
        "192k",
        str(dst_path),
    ]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    return ffprobe_duration(dst_path)


def trim_audio_by_word_boundaries(
    audio_path: Path,
    raw_words: list[dict[str, Any]],
    lead_pad_s: float = 0.035,
    tail_pad_s: float = 0.075,
) -> tuple[list[dict[str, Any]], float]:
    """Recap Runic v3.0 P0: trim Edge-TTS built-in ~475ms dead silence while keeping WordBoundary timestamps locked."""
    raw_dur = ffprobe_duration(audio_path)
    if not raw_words or raw_dur <= 0.25:
        return raw_words, raw_dur
    sorted_words = sorted(raw_words, key=lambda w: w["start"])
    trim_start = max(0.0, sorted_words[0]["start"] - lead_pad_s)
    trim_end = min(raw_dur, sorted_words[-1]["end"] + tail_pad_s)
    if (trim_end - trim_start) >= 0.20 and (trim_start >= 0.025 or (raw_dur - trim_end) >= 0.04):
        tmp_out = audio_path.with_name(audio_path.stem + "_trim.mp3")
        new_dur = slice_audio_segment(audio_path, tmp_out, trim_start, trim_end)
        tmp_out.replace(audio_path)
        shifted = [
            {
                "text": w["text"],
                "start": max(0.0, round(w["start"] - trim_start, 4)),
                "end": max(max(0.0, round(w["start"] - trim_start, 4)) + 0.01, round(w["end"] - trim_start, 4)),
            }
            for w in sorted_words
        ]
        return shifted, new_dur
    return sorted_words, raw_dur


def align_paragraph_words_to_scenes(
    scene_texts: list[str], combined_words: list[dict[str, Any]]
) -> tuple[bool, float, list[dict[str, Any]], str]:
    """Recap Runic v3.0 P2: map multi-scene paragraph WordBoundary tokens back onto individual scenes."""
    if len(scene_texts) < 2 or not combined_words:
        return False, 0.0, [], "insufficient_inputs"

    def _norm(s: str) -> str:
        return re.sub(r"[^a-z0-9]", "", (s or "").lower())

    sorted_words = sorted(combined_words, key=lambda w: w["start"])
    w_norms = [_norm(w["text"]) for w in sorted_words]

    cursor = 0
    matched_total = 0
    expected_total = 0
    slices: list[dict[str, Any]] = []

    for s_idx, stext in enumerate(scene_texts):
        tokens = [_norm(t) for t in re.split(r"\s+", stext or "") if _norm(t)]
        expected_total += len(tokens)
        start_idx = cursor
        matched_in_scene = 0

        for tok in tokens:
            if cursor >= len(sorted_words):
                break
            found_at = -1
            limit = min(len(sorted_words), cursor + 5)
            for k in range(cursor, limit):
                wn = w_norms[k]
                if wn == tok or (len(tok) >= 3 and wn and (tok.startswith(wn) or wn.startswith(tok))):
                    found_at = k
                    break
            if found_at != -1:
                end_at = found_at
                if (
                    len(w_norms[found_at]) < len(tok)
                    and found_at + 1 < len(sorted_words)
                    and w_norms[found_at + 1]
                    and tok.endswith(w_norms[found_at + 1])
                ):
                    end_at = found_at + 1
                cursor = end_at + 1
                matched_in_scene += 1
                matched_total += 1

        if s_idx == len(scene_texts) - 1 and cursor < len(sorted_words):
            cursor = len(sorted_words)

        if cursor <= start_idx or matched_in_scene == 0:
            ratio = matched_total / max(1, expected_total)
            return False, ratio, [], f"scene_{s_idx}_unaligned"

        sw = sorted_words[start_idx:cursor]
        slices.append({"words": sw, "first_start": sw[0]["start"], "last_end": sw[-1]["end"]})

    for i in range(1, len(slices)):
        if slices[i]["first_start"] < slices[i - 1]["last_end"] - 0.06:
            return False, matched_total / max(1, expected_total), [], "non_monotonic_boundary"

    match_ratio = matched_total / max(1, expected_total)
    if match_ratio < 0.85:
        return False, match_ratio, [], f"low_match_ratio_{match_ratio:.2f}"
    return True, match_ratio, slices, "ok"


async def synth_scene_audio(text: str, voice: str, rate: str, out_mp3: Path) -> list[dict[str, Any]]:
    spoken = format_spoken_for_tts(text)
    communicate = edge_tts.Communicate(text=spoken, voice=voice, rate=rate, boundary="WordBoundary")
    words: list[dict[str, Any]] = []
    with out_mp3.open("wb") as f:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start_s = chunk["offset"] / 10_000_000
                dur_s = chunk["duration"] / 10_000_000
                words.append({"text": chunk["text"], "start": start_s, "end": start_s + dur_s})
    return words


def prepare_frame(src_path: Path, dst_path: Path) -> None:
    with Image.open(src_path) as img:
        rgb = img.convert("RGB")
        fitted = ImageOps.fit(rgb, (WIDTH, HEIGHT), method=Image.Resampling.LANCZOS)
        # Restore crisp chalk edges after upscaling 756x1344 -> 1080x1920
        sharpened = fitted.filter(ImageFilter.UnsharpMask(radius=1.2, percent=115, threshold=2))
        sharpened.save(dst_path, format="PNG")


def chunk_words(word_events: list[dict[str, Any]], max_words: int = 3, max_chars: int = 20) -> list[list[dict[str, Any]]]:
    """Group words into single-line chunks that NEVER cross scene or sentence boundaries."""
    chunks: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    current_len = 0

    for w in word_events:
        wlen = len(w["text"])
        if current:
            prev = current[-1]
            prev_text = prev["text"].rstrip("\"'”’)")
            scene_changed = w.get("scene_idx") != prev.get("scene_idx")
            pause_gap = (w["start"] - prev["end"]) >= 0.22
            sentence_ended = prev_text.endswith((".", "!", "?", ";"))
            clause_ended = prev_text.endswith(",") and len(current) >= 2
            projected = current_len + 1 + wlen
            if (
                scene_changed
                or pause_gap
                or sentence_ended
                or clause_ended
                or len(current) >= max_words
                or projected > max_chars
            ):
                chunks.append(current)
                current = [w]
                current_len = wlen
                continue
        current.append(w)
        current_len = wlen if len(current) == 1 else current_len + 1 + wlen

    if current:
        chunks.append(current)
    return chunks


def build_ass_subtitles(word_events: list[dict[str, Any]], ass_path: Path) -> None:
    # Alignment=8 (top-centre) + explicit \pos(540,1480) + WrapStyle: 2 (no wrap)
    # guarantees pixel-locked single-line captions with zero cross-sentence bleed or overlap.
    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {WIDTH}\n"
        f"PlayResY: {HEIGHT}\n"
        "WrapStyle: 2\n"
        "ScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Default,Arial,72,&H00FFFFFF,&H0000D7FF,&H00000000,&H80000000,"
        "-1,0,0,0,100,100,0,0,1,6,2,8,60,60,0,1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    lines: list[str] = [header]
    pos_tag = r"{\an8\pos(540,1480)}"

    chunks = chunk_words(word_events, max_words=3, max_chars=20)
    prev_end_cs = 0

    for c_idx, chunk in enumerate(chunks):
        next_chunk_start = chunks[c_idx + 1][0]["start"] if c_idx + 1 < len(chunks) else None
        for active_idx, active_word in enumerate(chunk):
            start_s = max(active_word["start"], prev_end_cs / 100.0)
            if active_idx + 1 < len(chunk):
                end_s = chunk[active_idx + 1]["start"]
            else:
                end_s = active_word["end"]
                if next_chunk_start is not None:
                    end_s = min(end_s, max(start_s + 0.02, next_chunk_start - 0.01))
            if end_s <= start_s:
                end_s = start_s + 0.05

            start_cs = max(prev_end_cs, int(round(start_s * 100)))
            end_cs = max(start_cs + 1, int(round(end_s * 100)))
            if next_chunk_start is not None and active_idx + 1 == len(chunk):
                next_cs = int(round(next_chunk_start * 100))
                if end_cs > next_cs and next_cs > start_cs:
                    end_cs = next_cs
            prev_end_cs = end_cs

            parts: list[str] = []
            for j, w in enumerate(chunk):
                txt = escape_ass_text(w["text"])
                if j == active_idx:
                    parts.append(r"{\c&H0000D7FF&}" + txt + r"{\c&H00FFFFFF&}")
                else:
                    parts.append(txt)
            dialogue = (
                f"Dialogue: 0,{format_ass_time(start_cs / 100.0)},{format_ass_time(end_cs / 100.0)},"
                f"Default,,0,0,0,,{pos_tag}{' '.join(parts)}\n"
            )
            lines.append(dialogue)

    ass_path.write_text("".join(lines), encoding="utf-8")


def render_scene_clip(frame_png: Path, duration: float, clip_mp4: Path, zoom_in: bool) -> None:
    """Sub-pixel floating-point affine Ken Burns piped to FFmpeg (zero zoompan jitter)."""
    total_frames = max(2, int(round(duration * FPS)))
    zoom_delta = 0.065

    cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "rawvideo",
        "-vcodec",
        "rawvideo",
        "-s",
        f"{WIDTH}x{HEIGHT}",
        "-pix_fmt",
        "rgb24",
        "-r",
        str(FPS),
        "-i",
        "-",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "12",
        "-pix_fmt",
        "yuv420p",
        "-an",
        str(clip_mp4),
    ]

    with Image.open(frame_png) as src_img:
        base = src_img.convert("RGB")
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        assert proc.stdin is not None
        try:
            for i in range(total_frames):
                t = i / (total_frames - 1)
                # Gentle smoothstep easing so motion starts and settles smoothly
                eased = t * t * (3.0 - 2.0 * t)
                scale = (1.0 + zoom_delta * eased) if zoom_in else (1.0 + zoom_delta * (1.0 - eased))
                inv = 1.0 / scale
                dx = (WIDTH * (1.0 - inv)) * 0.5
                dy = (HEIGHT * (1.0 - inv)) * 0.5
                frame = base.transform(
                    (WIDTH, HEIGHT),
                    Image.Transform.AFFINE,
                    (inv, 0.0, dx, 0.0, inv, dy),
                    resample=Image.Resampling.BICUBIC,
                )
                proc.stdin.write(frame.tobytes())
        finally:
            proc.stdin.close()
        stderr_out = proc.stderr.read().decode("utf-8", errors="ignore") if proc.stderr else ""
        if proc.wait() != 0:
            raise RuntimeError(f"FFmpeg clip encode failed: {stderr_out[:400]}")


def pad_scene_audio(src_mp3: Path, dst_wav: Path, pause_sec: float) -> float:
    """Convert scene MP3 to 44.1kHz stereo WAV with a gentle natural breathing pause at the end."""
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(src_mp3),
        "-af",
        f"apad=pad_dur={pause_sec:.3f}",
        "-ar",
        "44100",
        "-ac",
        "2",
        str(dst_wav),
    ]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    return ffprobe_duration(dst_wav)


def render_video_clip(src_mp4: Path, duration: float, clip_mp4: Path) -> None:
    """Normalise an animated Google Flow .mp4 clip to match exact scene duration & format."""
    vf = (
        f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,"
        f"crop={WIDTH}:{HEIGHT},fps={FPS},"
        f"tpad=stop_mode=clone:stop_duration={duration + 2.0:.3f},"
        "format=yuv420p"
    )
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(src_mp4),
        "-vf",
        vf,
        "-t",
        f"{duration:.3f}",
        "-r",
        str(FPS),
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "12",
        "-pix_fmt",
        "yuv420p",
        "-an",
        str(clip_mp4),
    ]
    subprocess.run(cmd, check=True, capture_output=True, text=True)


def escape_ffmpeg_filter_path(path: Path) -> str:
    return str(path.resolve()).replace("\\", "/").replace(":", "\\:")


def build_watermark_png(out_png: Path, label: str = "Chalk Mind", opacity: float = 0.42) -> Path | None:
    """Create a seamless transparent RGBA watermark (knocked-out chalk logo + label)."""
    logo_path = ROOT_DIR / "assets" / "brand" / "chalkmind_logo.png"
    if not logo_path.exists():
        return None

    with Image.open(logo_path) as raw:
        rgb = raw.convert("RGB")
        # Crop tightly around the drawn stickman + gold star (remove excess outer slate margin)
        w, h = rgb.size
        cropped = rgb.crop((int(w * 0.16), int(h * 0.08), int(w * 0.84), int(h * 0.90)))
        icon_size = 76
        cropped = cropped.resize((icon_size, icon_size), Image.Resampling.LANCZOS)

        # Convert dark slate background to transparent alpha so only white/gold chalk shows
        rgba = Image.new("RGBA", (icon_size, icon_size))
        src_px = cropped.load()
        dst_px = rgba.load()
        for y in range(icon_size):
            for x in range(icon_size):
                r, g, b = src_px[x, y]
                lum = 0.299 * r + 0.587 * g + 0.114 * b
                a = max(0, min(255, int((lum - 38.0) * 2.3)))
                dst_px[x, y] = (r, g, b, int(a * opacity))

    # Load crisp sans-serif font
    font = None
    for candidate in ("C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf"):
        if Path(candidate).exists():
            font = ImageFont.truetype(candidate, 34)
            break
    if font is None:
        font = ImageFont.load_default()

    dummy = Image.new("RGBA", (10, 10))
    bbox = ImageDraw.Draw(dummy).textbbox((0, 0), label, font=font)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]

    gap = 12
    pad = 8
    canvas_w = pad + icon_size + gap + text_w + pad
    canvas_h = max(icon_size, text_h) + pad * 2
    canvas = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    canvas.alpha_composite(rgba, (pad, (canvas_h - icon_size) // 2))

    draw = ImageDraw.Draw(canvas)
    text_x = pad + icon_size + gap
    text_y = (canvas_h - text_h) // 2 - bbox[1]
    alpha_val = int(255 * opacity)
    # Soft dark drop-shadow + chalk-white label
    draw.text((text_x + 2, text_y + 2), label, font=font, fill=(0, 0, 0, int(alpha_val * 0.75)))
    draw.text((text_x, text_y), label, font=font, fill=(245, 245, 245, alpha_val))

    canvas.save(out_png, format="PNG")
    return out_png


def render_from_plan(plan_path: Path) -> dict[str, Any]:
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    slug = plan["slug"]
    brand_cfg_path = ROOT_DIR / "data" / "brand_channels.json"
    brand_cfg: dict[str, Any] = {}
    if brand_cfg_path.exists():
        try:
            brand_cfg = json.loads(brand_cfg_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            brand_cfg = {}
    brand_rvc: dict[str, Any] = brand_cfg.get("rvc") or {}
    brand_cadence: dict[str, Any] = brand_cfg.get("cadence") or {}

    def _resolve_root(p: str) -> Path:
        cand = Path(p)
        return cand if cand.is_absolute() else (ROOT_DIR / cand).resolve()

    voice = plan.get("voice") or brand_cfg.get("default_voice") or "en-US-BrianNeural"
    rate = plan.get("rate") or brand_cfg.get("default_rate") or "-2%"
    voice_preset = plan.get("voice_preset") or brand_cfg.get("default_voice_preset") or "recap-runic"
    voice_pitch = float(plan.get("voice_pitch", 0.0))
    whisper_model = plan.get("whisper_model", "base.en")
    cadence_mode = str(plan.get("cadence_mode") or brand_cadence.get("mode") or "natural_v2").lower()
    trim_silence = bool(plan.get("trim_silence", brand_cadence.get("trim_silence", cadence_mode == "natural_v2")))
    paragraph_group_size = int(
        plan.get("paragraph_group_size", brand_cadence.get("paragraph_group_size", 4 if cadence_mode == "natural_v2" else 1))
    )
    default_scene_pause = float(
        plan.get("scene_pause_sec", brand_cadence.get("scene_pause_sec", 0.26 if trim_silence else SCENE_PAUSE_SEC))
    )
    rvc_model_path = _resolve_root(
        plan.get("rvc_model_path") or brand_rvc.get("model_path") or "assets/voice/model/mike_voice.pth"
    )
    rvc_index_path = _resolve_root(
        plan.get("rvc_index_path") or brand_rvc.get("index_path") or "assets/voice/model/mike_voice.index"
    )
    rvc_enabled = bool(plan.get("rvc_enabled", brand_rvc.get("enabled", False))) and rvc_model_path.exists()
    rvc_pitch = int(plan.get("rvc_pitch", brand_rvc.get("pitch", 0)))
    rvc_index_rate = float(plan.get("rvc_index_rate", brand_rvc.get("index_rate", 0.40)))
    rvc_protect = float(plan.get("rvc_protect", brand_rvc.get("protect", 0.45)))
    rvc_f0_method = str(plan.get("rvc_f0_method") or brand_rvc.get("f0_method") or "rmvpe")
    clip_prefix = (plan.get("clip_prefix") or "").strip().rstrip("_")
    scenes = plan["scenes"]
    if not scenes:
        raise ValueError("Plan must include at least one scene.")

    now = datetime.now()
    ts_prefix = now.strftime("%Y-%m-%d_%H-%M")
    bundle_dir = OUTPUT_DIR / f"{ts_prefix}_{slug}"
    final_dir = bundle_dir / "final"
    images_dir = bundle_dir / "images"
    audio_dir = bundle_dir / "audio"
    captions_dir = bundle_dir / "captions"
    build_dir = bundle_dir / "build"
    for d in (final_dir, images_dir, audio_dir, captions_dir, build_dir):
        d.mkdir(parents=True, exist_ok=True)

    # Save a snapshot of the plan used for this run
    plan_snapshot = bundle_dir / "plan.json"
    if plan_path.resolve() != plan_snapshot.resolve():
        shutil.copyfile(plan_path, plan_snapshot)

    # Stage 1: Prepare frames & synthesize TTS (Recap Runic v3.0 P2 paragraph-grouped + P0 WordBoundary trim)
    prepared_scenes: list[dict[str, Any]] = []
    for idx, scene in enumerate(scenes):
        src_img = Path(scene["image_path"])
        if not src_img.is_absolute():
            src_img = (plan_path.parent / src_img).resolve()
        if not src_img.exists():
            raise FileNotFoundError(f"Missing frame for scene {idx}: {src_img}")
        img_stem = f"{clip_prefix}_scene_{idx:02d}" if clip_prefix else f"scene_{idx:02d}"
        norm_img = images_dir / f"{img_stem}.png"
        prepare_frame(src_img, norm_img)
        prepared_scenes.append(
            {
                "idx": idx,
                "scene": scene,
                "norm_img": norm_img,
                "scene_text": (scene.get("text") or "").strip(),
                "scene_rate": str(scene.get("rate", rate)),
                "audio_override": scene.get("audio_path"),
                "audio_mp3": audio_dir / f"scene_{idx:02d}.mp3",
                "words": [],
                "pre_synth": False,
            }
        )

    # P2: Batch contiguous TTS scenes (up to paragraph_group_size) for natural cross-sentence prosody
    if paragraph_group_size > 1:
        gi = 0
        while gi < len(prepared_scenes):
            item = prepared_scenes[gi]
            if item["audio_override"] or not item["scene_text"]:
                gi += 1
                continue
            run = [item]
            gi += 1
            while (
                gi < len(prepared_scenes)
                and len(run) < paragraph_group_size
                and not prepared_scenes[gi]["audio_override"]
                and prepared_scenes[gi]["scene_text"]
                and prepared_scenes[gi]["scene_rate"] == item["scene_rate"]
            ):
                run.append(prepared_scenes[gi])
                gi += 1
            if len(run) < 2:
                continue

            para_mp3 = build_dir / f"para_{run[0]['idx']:02d}_{run[-1]['idx']:02d}.mp3"
            joined_text = " ".join(r["scene_text"] for r in run)
            try:
                para_words = asyncio.run(synth_scene_audio(joined_text, voice=voice, rate=item["scene_rate"], out_mp3=para_mp3))
                ok, _ratio, slices, _reason = align_paragraph_words_to_scenes([r["scene_text"] for r in run], para_words)
                if ok and para_mp3.exists():
                    group_dur = ffprobe_duration(para_mp3)
                    for k, r in enumerate(run):
                        sl = slices[k]
                        prev_end = slices[k - 1]["last_end"] if k > 0 else 0.0
                        next_start = slices[k + 1]["first_start"] if k < len(run) - 1 else group_dur
                        s_start = max(0.0, sl["first_start"] - 0.035) if k == 0 else (prev_end + sl["first_start"]) / 2.0
                        s_end = min(group_dur, sl["last_end"] + 0.075) if k == len(run) - 1 else (sl["last_end"] + next_start) / 2.0
                        if trim_silence:
                            s_start = max(s_start, max(0.0, sl["first_start"] - 0.040))
                            s_end = min(s_end, min(group_dur, sl["last_end"] + 0.075))
                        if (s_end - s_start) < 0.15:
                            s_start = max(0.0, sl["first_start"] - 0.035)
                            s_end = min(group_dur, sl["last_end"] + 0.075)
                        slice_audio_segment(para_mp3, r["audio_mp3"], s_start, s_end)
                        shifted = [
                            {
                                "text": w["text"],
                                "start": max(0.0, round(w["start"] - s_start, 4)),
                                "end": max(max(0.0, round(w["start"] - s_start, 4)) + 0.01, round(w["end"] - s_start, 4)),
                            }
                            for w in sl["words"]
                        ]
                        r["words"] = align_punctuation_to_words(r["scene_text"], shifted)
                        r["pre_synth"] = True
            except Exception:  # noqa: BLE001
                for r in run:
                    r["pre_synth"] = False

    # Fallback / single-scene TTS synthesis + P0 WordBoundary dead-silence trimming
    rvc_jobs: list[tuple[str, Path, Path]] = []
    for item in prepared_scenes:
        idx = item["idx"]
        if item["audio_override"]:
            continue
        if not item["pre_synth"]:
            raw_words = asyncio.run(
                synth_scene_audio(item["scene_text"], voice=voice, rate=item["scene_rate"], out_mp3=item["audio_mp3"])
            )
            if trim_silence:
                raw_words, _ = trim_audio_by_word_boundaries(item["audio_mp3"], raw_words)
            item["words"] = align_punctuation_to_words(item["scene_text"], raw_words)
        if rvc_enabled:
            rvc_raw_wav = build_dir / f"scene_{idx:02d}_rvc_raw.wav"
            rvc_jobs.append((f"scene_{idx:02d}", item["audio_mp3"], rvc_raw_wav))
            item["rvc_raw_wav"] = rvc_raw_wav

    # Stage 2: Single-pass Applio batch-infer RVC (loads PyTorch/CUDA once for the entire Short)
    if rvc_jobs:
        import voice_processor

        voice_processor.convert_batch_with_rvc(
            rvc_jobs,
            model_path=rvc_model_path,
            index_path=rvc_index_path if rvc_index_path.exists() else None,
            pitch_shift=rvc_pitch,
            index_rate=rvc_index_rate,
            protect=rvc_protect,
            f0_method=rvc_f0_method,
        )

    # Stage 3: Post-process audio, assemble video clips, and lock monotonic timings
    scene_clips: list[Path] = []
    scene_audios: list[Path] = []
    all_words: list[dict[str, Any]] = []
    scene_timings: list[dict[str, Any]] = []
    real_voice_scenes = 0
    rvc_voice_scenes = 0
    cursor = 0.0

    for item in prepared_scenes:
        idx = item["idx"]
        scene = item["scene"]
        norm_img = item["norm_img"]
        scene_text = item["scene_text"]
        audio_override = item["audio_override"]

        if audio_override:
            import voice_processor

            src_audio = Path(audio_override)
            if not src_audio.is_absolute():
                src_audio = (plan_path.parent / src_audio).resolve()
            if not src_audio.exists():
                raise FileNotFoundError(f"Missing real voice audio for scene {idx}: {src_audio}")
            clean_wav = audio_dir / f"scene_{idx:02d}_clean.wav"
            voice_processor.process_voice_audio(
                src_audio,
                clean_wav,
                preset=voice_preset,
                pitch_semitones=voice_pitch,
            )
            words = voice_processor.extract_word_timestamps(
                clean_wav,
                expected_text=scene_text or None,
                model_size=whisper_model,
            )
            if not scene_text:
                scene_text = " ".join(w["text"] for w in words)
            pause = float(scene.get("pause_sec", default_scene_pause if idx < len(scenes) - 1 else 0.85))
            audio_wav = audio_dir / f"scene_{idx:02d}.wav"
            dur = pad_scene_audio(clean_wav, audio_wav, pause_sec=pause)
            real_voice_scenes += 1
        else:
            words = item["words"]
            narration_src = item["audio_mp3"]
            if rvc_enabled and item.get("rvc_raw_wav"):
                import voice_processor

                rvc_clean_wav = audio_dir / f"scene_{idx:02d}_rvc.wav"
                # Preserve exact WordBoundary timing: never trim silence after RVC conversion
                voice_processor.process_voice_audio(
                    item["rvc_raw_wav"],
                    rvc_clean_wav,
                    preset=voice_preset,
                    pitch_semitones=0.0,
                    trim_silence=False,
                )
                narration_src = rvc_clean_wav
                rvc_voice_scenes += 1
            pause = float(scene.get("pause_sec", default_scene_pause if idx < len(scenes) - 1 else 0.85))
            audio_wav = audio_dir / f"scene_{idx:02d}.wav"
            dur = pad_scene_audio(narration_src, audio_wav, pause_sec=pause)

        for w in words:
            all_words.append(
                {"text": w["text"], "start": cursor + w["start"], "end": cursor + w["end"], "scene_idx": idx}
            )

        clip_mp4 = build_dir / f"clip_{idx:02d}.mp4"
        video_override = scene.get("video_path")
        src_video: Path | None = None
        if video_override:
            cand = Path(video_override)
            src_video = cand if cand.is_absolute() else (plan_path.parent / cand).resolve()
        else:
            clips_dir = plan_path.parent / "clips"
            prefixed = clips_dir / f"{clip_prefix}_scene_{idx:02d}.mp4" if clip_prefix else None
            globbed = sorted(clips_dir.glob(f"*_scene_{idx:02d}.mp4")) if clips_dir.exists() else []
            auto_clip = clips_dir / f"scene_{idx:02d}.mp4"
            if prefixed and prefixed.exists():
                src_video = prefixed
            elif globbed:
                src_video = globbed[0]
            elif auto_clip.exists():
                src_video = auto_clip

        clip_dur = dur + (0.05 if idx == len(scenes) - 1 else 0.0)
        if src_video and src_video.exists():
            render_video_clip(src_video, duration=clip_dur, clip_mp4=clip_mp4)
        else:
            render_scene_clip(norm_img, duration=clip_dur, clip_mp4=clip_mp4, zoom_in=(idx % 2 == 0))

        scene_clips.append(clip_mp4)
        scene_audios.append(audio_wav)
        scene_timings.append({"index": idx, "start": round(cursor, 3), "duration": round(dur, 3), "text": scene_text})
        cursor += dur

    # Concat video clips
    vlist = build_dir / "vlist.txt"
    vlist.write_text("\n".join(f"file '{p.resolve().as_posix()}'" for p in scene_clips) + "\n", encoding="utf-8")
    raw_video = build_dir / "video_raw.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(vlist), "-c", "copy", str(raw_video)],
        check=True,
        capture_output=True,
        text=True,
    )

    # Concat narration audio
    alist = build_dir / "alist.txt"
    alist.write_text("\n".join(f"file '{p.resolve().as_posix()}'" for p in scene_audios) + "\n", encoding="utf-8")
    narration_wav = audio_dir / "narration.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(alist), "-c", "copy", str(narration_wav)],
        check=True,
        capture_output=True,
        text=True,
    )

    # Recap Runic v3.0 Post-TTS Acoustic Breath Run-Length Audit
    breath_audit: dict[str, Any] | None = None
    try:
        import voice_processor

        breath_audit = voice_processor.audit_breath_runs(narration_wav)
    except Exception:  # noqa: BLE001
        breath_audit = None

    # Subtitles + plain transcript
    ass_path = captions_dir / "subtitles.ass"
    build_ass_subtitles(all_words, ass_path)
    transcript_path = captions_dir / "transcript.txt"
    transcript_path.write_text(
        "\n".join(f"[Scene {s['index']} | {s['start']:.2f}s] {s['text']}" for s in scene_timings) + "\n",
        encoding="utf-8",
    )

    # Optional BGM mixing (defaults to first track in assets/music/ unless bgm_path == "none")
    bgm_path_str = plan.get("bgm_path")
    bgm_file: Path | None = None
    if bgm_path_str not in ("none", "off", False):
        if bgm_path_str and bgm_path_str != "auto":
            bgm_file = Path(bgm_path_str)
            if not bgm_file.is_absolute():
                bgm_file = (ROOT_DIR / bgm_file).resolve()
        else:
            music_dir = ROOT_DIR / "assets" / "music"
            if music_dir.exists():
                candidates = sorted(
                    p for p in music_dir.iterdir() if p.suffix.lower() in {".mp3", ".wav", ".m4a"} and not p.name.startswith("_")
                )
                if candidates:
                    bgm_file = candidates[0]

    final_video = final_dir / "video.mp4"
    ass_filter = f"ass='{escape_ffmpeg_filter_path(ass_path)}'"

    wm_enabled = plan.get("watermark", True)
    wm_file = build_watermark_png(build_dir / "watermark.png") if wm_enabled else None

    cmd = ["ffmpeg", "-y", "-i", str(raw_video), "-i", str(narration_wav)]
    filter_parts: list[str] = ["[0:v]unsharp=3:3:0.35:3:3:0.0[vsharp]"]
    v_label = "vsharp"
    next_input_idx = 2

    if wm_file and wm_file.exists():
        cmd.extend(["-i", str(wm_file)])
        filter_parts.append(f"[{v_label}][{next_input_idx}:v]overlay=48:140[vwm]")
        v_label = "vwm"
        next_input_idx += 1

    filter_parts.append(f"[{v_label}]{ass_filter}[v]")

    if bgm_file and bgm_file.exists():
        fade_start = max(0.0, cursor - 0.75)
        cmd.extend(["-stream_loop", "-1", "-i", str(bgm_file)])
        filter_parts.append(
            f"[{next_input_idx}:a]volume=0.14,afade=t=out:st={fade_start:.2f}:d=0.70[bgm];"
            f"[1:a][bgm]amix=inputs=2:duration=first:dropout_transition=2[a]"
        )
        a_map = "[a]"
    else:
        a_map = "1:a:0"

    cmd.extend(
        [
            "-filter_complex",
            ";".join(filter_parts),
            "-map",
            "[v]",
            "-map",
            a_map,
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-maxrate",
            "7M",
            "-bufsize",
            "14M",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            "-shortest",
            str(final_video),
        ]
    )

    subprocess.run(cmd, check=True, capture_output=True, text=True)

    # Cover + Caption
    cover_idx = int(plan.get("cover_scene_index", 0))
    cover_idx = max(0, min(cover_idx, len(scenes) - 1))
    cover_dst = final_dir / "cover.png"
    cover_stem = f"{clip_prefix}_scene_{cover_idx:02d}" if clip_prefix else f"scene_{cover_idx:02d}"
    shutil.copyfile(images_dir / f"{cover_stem}.png", cover_dst)

    hashtags = " ".join(plan.get("hashtags", []))
    caption_text = f"{plan.get('title', slug)}\n\n{plan.get('caption', '')}\n\n{hashtags}".strip() + "\n"
    caption_dst = final_dir / "caption.txt"
    caption_dst.write_text(caption_text, encoding="utf-8")

    # Downstream verification via ffprobe
    probe = ffprobe_stream_info(final_video)
    stream = probe["streams"][0]
    fmt = probe["format"]
    if stream["width"] != WIDTH or stream["height"] != HEIGHT:
        raise RuntimeError(f"Output resolution mismatch: {stream['width']}x{stream['height']}")

    manifest = {
        "slug": slug,
        "status": "pending_approval",
        "bundle_dir": str(bundle_dir),
        "generated_at": now.isoformat(),
        "folders": {
            "final": str(final_dir),
            "images": str(images_dir),
            "audio": str(audio_dir),
            "captions": str(captions_dir),
            "build": str(build_dir),
        },
        "video": str(final_video),
        "cover": str(cover_dst),
        "caption": str(caption_dst),
        "subtitles": str(ass_path),
        "transcript": str(transcript_path),
        "width": stream["width"],
        "height": stream["height"],
        "codec": stream["codec_name"],
        "duration_seconds": round(float(fmt["duration"]), 2),
        "size_bytes": int(fmt["size"]),
        "voice": (
            f"rvc:{rvc_model_path.stem}" if rvc_voice_scenes > 0 and real_voice_scenes == 0
            else voice if real_voice_scenes == 0
            else f"real:{voice_preset}"
        ),
        "voice_source": (
            "real_processed" if real_voice_scenes == len(scenes)
            else "edge_tts_rvc" if rvc_voice_scenes == len(scenes)
            else "hybrid" if (real_voice_scenes > 0 or rvc_voice_scenes > 0)
            else "edge_tts"
        ),
        "rate": rate,
        "voice_preset": voice_preset,
        "cadence_mode": cadence_mode,
        "rvc_index_rate": rvc_index_rate if rvc_enabled else None,
        "rvc_protect": rvc_protect if rvc_enabled else None,
        "breath_audit": breath_audit,
        "scenes": scene_timings,
        "rendered_at": datetime.now().isoformat(),
    }
    (bundle_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    try:
        import video_tracker

        rel_bundle = bundle_dir.relative_to(ROOT_DIR).as_posix()
        video_tracker.update_stage(
            slug=slug,
            stage="compiled",
            title=plan.get("title", slug),
            bundle_dir=rel_bundle,
        )
    except Exception:  # noqa: BLE001
        pass

    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Render a 9:16 faceless Short from a plan JSON.")
    parser.add_argument("--plan", required=True, help="Path to plan.json")
    args = parser.parse_args()
    manifest = render_from_plan(Path(args.plan).resolve())
    print(json.dumps(manifest, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
