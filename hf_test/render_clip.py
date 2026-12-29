r"""Isolated Chalk Mind HyperFrames clip renderer (drop-in for render_short.py clips/).

Renders a silent 1080x1920 30fps H.264 clip using HyperFrames + Three.js/SVG so
scripts/render_short.py can ingest it directly as clips/<prefix>_scene_ZZ.mp4
without modifying any production pipeline scripts.

Usage:
  .\.venv\Scripts\python.exe hf_test\render_clip.py --scene compositions/clip.html --duration 6.5 --out clips/d11_01_scene_02.mp4
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

HF_DIR = Path(__file__).resolve().parent
INDEX_HTML = HF_DIR / "index.html"
HF_VERSION = "hyperframes@0.10.81"


def patch_index(scene_rel: str, duration: float) -> None:
    dur_str = f"{duration:.3f}".rstrip("0").rstrip(".")
    html = INDEX_HTML.read_text(encoding="utf-8")
    html = re.sub(r'data-duration="[^"]+"', f'data-duration="{dur_str}"', html)
    html = re.sub(r'data-composition-src="[^"]+"', f'data-composition-src="{scene_rel}"', html)
    INDEX_HTML.write_text(html, encoding="utf-8")


def run_cmd(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, shell=False)


def ffprobe_video(mp4_path: Path) -> dict:
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height,codec_name,avg_frame_rate,nb_frames:format=duration,size",
            "-of",
            "json",
            str(mp4_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(proc.stdout)


def main() -> int:
    parser = argparse.ArgumentParser(description="Render silent 9:16 Chalk Mind clip via HyperFrames.")
    parser.add_argument("--scene", default="compositions/clip.html", help="Scene path relative to hf_test/")
    parser.add_argument("--duration", type=float, default=6.0, help="Clip duration in seconds (use next duration UP)")
    parser.add_argument("--out", required=True, help="Output MP4 path (e.g. output/.../clips/d11_01_scene_02.mp4)")
    parser.add_argument("--workers", type=int, default=4, help="Parallel Chrome workers (default: 4)")
    parser.add_argument("--skip-check", action="store_true", help="Skip hyperframes check gate")
    args = parser.parse_args()

    scene_rel = args.scene.replace("\\", "/")
    scene_file = (HF_DIR / scene_rel).resolve()
    if not scene_file.exists():
        print(f"ERROR: scene file not found: {scene_file}", file=sys.stderr)
        return 1

    out_path = Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    patch_index(scene_rel, args.duration)

    npx = "npx.cmd" if sys.platform == "win32" else "npx"

    if not args.skip_check:
        chk = run_cmd([npx, "--yes", HF_VERSION, "check", "--json"], HF_DIR)
        if chk.returncode != 0:
            print("ERROR: hyperframes check failed:\n" + chk.stdout[-1200:] + "\n" + chk.stderr[-600:], file=sys.stderr)
            return chk.returncode

    t0 = time.perf_counter()
    ren = run_cmd(
        [npx, "--yes", HF_VERSION, "render", "--workers", str(args.workers), "--output", str(out_path)],
        HF_DIR,
    )
    elapsed = round(time.perf_counter() - t0, 2)
    if ren.returncode != 0 or not out_path.exists() or out_path.stat().st_size == 0:
        print("ERROR: hyperframes render failed:\n" + ren.stdout[-1200:] + "\n" + ren.stderr[-600:], file=sys.stderr)
        return ren.returncode or 1

    probe = ffprobe_video(out_path)
    stream = (probe.get("streams") or [{}])[0]
    fmt = probe.get("format") or {}
    summary = {
        "ok": True,
        "output": str(out_path),
        "render_seconds": elapsed,
        "width": stream.get("width"),
        "height": stream.get("height"),
        "codec": stream.get("codec_name"),
        "fps": stream.get("avg_frame_rate"),
        "duration": round(float(fmt.get("duration", 0)), 3),
        "size_bytes": int(fmt.get("size", 0)),
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
