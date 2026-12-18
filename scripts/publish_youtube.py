"""YouTube Data API v3 Shorts Publisher ($0 Free Quota).

Stores OAuth credentials locally in secrets/ (git-ignored):
  - secrets/youtube_client_secret.json (downloaded from Google Cloud Console)
  - secrets/youtube_token.json         (auto-generated on first --auth run)
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

ROOT_DIR = Path(__file__).resolve().parent.parent
SECRETS_DIR = ROOT_DIR / "secrets"
CLIENT_SECRET_FILE = SECRETS_DIR / "youtube_client_secret.json"
TOKEN_FILE = SECRETS_DIR / "youtube_token.json"

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]


def auth_status() -> dict[str, Any]:
    has_secret = CLIENT_SECRET_FILE.exists()
    has_token = TOKEN_FILE.exists()
    token_valid = False
    if has_token:
        try:
            creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
            token_valid = bool(creds.valid or creds.refresh_token)
        except Exception:  # noqa: BLE001
            token_valid = False
    return {
        "client_secret_present": has_secret,
        "client_secret_path": str(CLIENT_SECRET_FILE),
        "token_present": has_token,
        "token_usable": token_valid,
        "ready": has_secret and token_valid,
    }


def get_credentials(interactive: bool = False) -> Credentials:
    creds: Credentials | None = None
    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)

    if creds and creds.valid:
        return creds

    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
        return creds

    if not interactive:
        raise RuntimeError(
            "YouTube OAuth token missing or expired. Run: "
            r".\.venv\Scripts\python.exe scripts\publish_youtube.py --auth"
        )

    if not CLIENT_SECRET_FILE.exists():
        raise FileNotFoundError(
            f"Missing {CLIENT_SECRET_FILE}. Download your Desktop App OAuth client JSON "
            "from Google Cloud Console -> APIs & Services -> Credentials."
        )

    SECRETS_DIR.mkdir(parents=True, exist_ok=True)
    flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET_FILE), SCOPES)
    creds = flow.run_local_server(port=0)
    TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
    return creds


def parse_caption_file(caption_path: Path, fallback_title: str) -> tuple[str, str, list[str]]:
    if not caption_path.exists():
        return fallback_title[:100], "#Shorts", ["shorts"]
    raw = caption_path.read_text(encoding="utf-8").strip()
    lines = [l.strip() for l in raw.splitlines()]
    title = (lines[0] if lines and lines[0] else fallback_title)[:100]
    description = "\n".join(lines[1:]).strip()
    if "#shorts" not in description.lower() and "#shorts" not in title.lower():
        description = f"{description}\n\n#Shorts".strip()
    tags = [w.lstrip("#") for w in description.split() if w.startswith("#")][:15]
    return title, description, tags


def upload_bundle(
    bundle_dir: str | Path,
    privacy: str = "private",
    publish_at: str | None = None,
    category_id: str = "22",
    made_for_kids: bool = False,
) -> dict[str, Any]:
    if privacy not in {"private", "unlisted", "public"}:
        raise ValueError("privacy must be one of: private, unlisted, public")

    bdir = Path(bundle_dir)
    if not bdir.is_absolute():
        bdir = (ROOT_DIR / bdir).resolve()
    video_path = bdir / "final" / "video.mp4"
    if not video_path.exists():
        video_path = bdir / "video.mp4"
    if not video_path.exists():
        raise FileNotFoundError(f"Missing video.mp4 in {bdir} or {bdir / 'final'}")

    caption_path = bdir / "final" / "caption.txt"
    if not caption_path.exists():
        caption_path = bdir / "caption.txt"
    title, description, tags = parse_caption_file(caption_path, fallback_title=bdir.name)
    creds = get_credentials(interactive=False)
    youtube = build("youtube", "v3", credentials=creds)

    status_block: dict[str, Any] = {
        "privacyStatus": "private" if publish_at else privacy,
        "selfDeclaredMadeForKids": made_for_kids,
    }
    if publish_at:
        status_block["publishAt"] = publish_at

    body = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags,
            "categoryId": category_id,
        },
        "status": status_block,
    }

    media = MediaFileUpload(str(video_path), mimetype="video/mp4", chunksize=4 * 1024 * 1024, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        _, response = request.next_chunk()

    video_id = response["id"]
    url = f"https://youtube.com/shorts/{video_id}"
    result = {
        "status": "uploaded",
        "video_id": video_id,
        "url": url,
        "title": title,
        "privacy": status_block["privacyStatus"],
        "publish_at": publish_at,
        "uploaded_at": datetime.now(timezone.utc).isoformat(),
    }

    manifest_path = bdir / "manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["youtube"] = result
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Authenticate and upload a Short bundle to YouTube.")
    parser.add_argument("--status", action="store_true", help="Check local OAuth credential status.")
    parser.add_argument("--auth", action="store_true", help="Run interactive browser OAuth and save token.")
    parser.add_argument("--bundle", help="Path to output/<date>_<slug> bundle folder.")
    parser.add_argument("--privacy", choices=["private", "unlisted", "public"], default="private")
    parser.add_argument("--schedule", default=None, help="ISO-8601 UTC publishAt time (e.g. 2026-12-19T11:00:00Z).")
    parser.add_argument("--category-id", default="22", help="YouTube category ID (22=People & Blogs, 27=Education).")
    args = parser.parse_args()

    if args.status:
        print(json.dumps(auth_status(), indent=2))
        return 0
    if args.auth:
        get_credentials(interactive=True)
        print(json.dumps({"authenticated": True, "token_path": str(TOKEN_FILE)}, indent=2))
        return 0
    if args.bundle:
        res = upload_bundle(
            bundle_dir=args.bundle,
            privacy=args.privacy,
            publish_at=args.schedule,
            category_id=args.category_id,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
