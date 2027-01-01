"""YouTube Data API v3 & Analytics API automation manager."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .config import CREDENTIALS_DIR, ROOT_DIR, get_env

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]


def _resolve_cred_path(env_name: str, default_rel: str) -> Path:
    val = get_env(env_name, default_rel)
    p = Path(val)
    return p if p.is_absolute() else (ROOT_DIR / p)


def get_credentials():
    """Load or run OAuth2 browser consent flow to obtain YouTube API credentials."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    client_secrets = _resolve_cred_path("YOUTUBE_CLIENT_SECRETS", "credentials/client_secrets.json")
    token_file = _resolve_cred_path("YOUTUBE_TOKEN_FILE", "credentials/token.json")
    CREDENTIALS_DIR.mkdir(parents=True, exist_ok=True)

    creds = None
    if token_file.exists():
        creds = Credentials.from_authorized_user_file(str(token_file), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not client_secrets.exists():
                raise FileNotFoundError(
                    f"Missing YouTube OAuth file: {client_secrets}\n"
                    "Follow the Google Cloud setup steps in README.md to download client_secrets.json."
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(client_secrets), SCOPES)
            creds = flow.run_local_server(port=0)
        token_file.write_text(creds.to_json(), encoding="utf-8")

    return creds


def _youtube_client():
    from googleapiclient.discovery import build

    return build("youtube", "v3", credentials=get_credentials())


def _analytics_client():
    from googleapiclient.discovery import build

    return build("youtubeAnalytics", "v2", credentials=get_credentials())


def upload_video(
    metadata_path: Path,
    privacy_status: str | None = None,
    publish_at_utc: str | None = None,
    playlist_id: str | None = None,
) -> dict[str, Any]:
    """Upload a built video, attach thumbnail, captions reminder, and optional schedule."""
    from googleapiclient.http import MediaFileUpload

    meta = json.loads(metadata_path.read_text(encoding="utf-8"))
    video_file = Path(meta["video_path"])
    if not video_file.exists():
        raise FileNotFoundError(f"Video file not found: {video_file}")

    youtube = _youtube_client()
    chosen_privacy = privacy_status or meta.get("privacy_status", "private")

    status_body: dict[str, Any] = {
        "privacyStatus": "private" if publish_at_utc else chosen_privacy,
        "selfDeclaredMadeForKids": bool(meta.get("made_for_kids", False)),
    }
    if meta.get("contains_synthetic_media"):
        status_body["containsSyntheticMedia"] = True
    if publish_at_utc:
        status_body["publishAt"] = publish_at_utc

    body = {
        "snippet": {
            "title": str(meta["title"])[:100],
            "description": str(meta["description"])[:5000],
            "tags": list(meta.get("tags", []))[:15],
            "categoryId": str(meta.get("category_id", "28")),
        },
        "status": status_body,
    }

    media = MediaFileUpload(str(video_file), chunksize=-1, resumable=True, mimetype="video/mp4")
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"[youtube] Upload progress: {int(status.progress() * 100)}%")

    video_id = response["id"]
    print(f"[youtube] Uploaded successfully: https://youtube.com/watch?v={video_id}")

    # Upload custom thumbnail if present
    thumb_path = Path(meta.get("thumbnail_path", ""))
    if thumb_path.exists():
        try:
            youtube.thumbnails().set(
                videoId=video_id,
                media_body=MediaFileUpload(str(thumb_path), mimetype="image/png"),
            ).execute()
            print("[youtube] Custom thumbnail attached.")
        except Exception as exc:
            print(f"[youtube] Note: thumbnail upload skipped ({exc})")

    # Upload SRT captions track if available
    srt_path = Path(meta.get("captions_srt_path", ""))
    if srt_path.exists():
        try:
            youtube.captions().insert(
                part="snippet",
                body={
                    "snippet": {
                        "videoId": video_id,
                        "language": "en",
                        "name": "English",
                        "isDraft": False,
                    }
                },
                media_body=MediaFileUpload(str(srt_path), mimetype="application/octet-stream"),
            ).execute()
            print("[youtube] Captions track uploaded.")
        except Exception as exc:
            print(f"[youtube] Note: caption upload skipped ({exc})")

    # Add to playlist if specified
    if playlist_id:
        youtube.playlistItems().insert(
            part="snippet",
            body={
                "snippet": {
                    "playlistId": playlist_id,
                    "resourceId": {"kind": "youtube#video", "videoId": video_id},
                }
            },
        ).execute()
        print(f"[youtube] Added video to playlist {playlist_id}.")

    return {
        "video_id": video_id,
        "url": f"https://youtube.com/watch?v={video_id}",
        "privacy": status_body["privacyStatus"],
        "publish_at_utc": publish_at_utc,
    }


def fetch_analytics(days: int = 28) -> dict[str, Any]:
    """Pull channel performance summary over the last N days."""
    analytics = _analytics_client()
    end_date = datetime.now(timezone.utc).date()
    start_date = end_date - timedelta(days=days)

    resp = analytics.reports().query(
        ids="channel==MINE",
        startDate=start_date.isoformat(),
        endDate=end_date.isoformat(),
        metrics="views,estimatedMinutesWatched,averageViewDuration,likes,comments,subscribersGained,subscribersLost",
    ).execute()

    headers = [h["name"] for h in resp.get("columnHeaders", [])]
    rows = resp.get("rows", [])
    summary = dict(zip(headers, rows[0])) if rows else {}
    return {
        "period_start": start_date.isoformat(),
        "period_end": end_date.isoformat(),
        "metrics": summary,
    }


def get_or_create_playlist(
    title: str,
    description: str = "",
    privacy_status: str = "public",
) -> str:
    """Return existing playlist ID matching title, or create a new YouTube playlist."""
    youtube = _youtube_client()
    page_token = None
    while True:
        resp = youtube.playlists().list(
            part="snippet",
            mine=True,
            maxResults=50,
            pageToken=page_token,
        ).execute()
        for item in resp.get("items", []):
            existing = (item.get("snippet", {}).get("title") or "").strip()
            if existing.lower() == title.strip().lower():
                return str(item["id"])
        page_token = resp.get("nextPageToken")
        if not page_token:
            break

    created = youtube.playlists().insert(
        part="snippet,status",
        body={
            "snippet": {
                "title": title[:150],
                "description": description[:5000],
            },
            "status": {
                "privacyStatus": privacy_status,
            },
        },
    ).execute()
    print(f"[youtube] Created playlist: {title} ({created['id']})")
    return str(created["id"])


def fetch_recent_titles(max_results: int = 50) -> list[str]:
    """Fetch recent uploaded video titles from the authenticated channel (2 quota units)."""
    youtube = _youtube_client()
    me = youtube.channels().list(part="contentDetails", mine=True).execute()
    items = me.get("items", [])
    if not items:
        return []
    uploads_id = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    resp = youtube.playlistItems().list(
        part="snippet",
        playlistId=uploads_id,
        maxResults=min(max_results, 50),
    ).execute()
    titles: list[str] = []
    for item in resp.get("items", []):
        title = (item.get("snippet", {}).get("title") or "").strip()
        if title:
            titles.append(title)
    return titles


def fetch_recent_comments(max_results: int = 20) -> list[dict[str, Any]]:
    """Fetch recent comment threads on your channel for review/replies."""
    youtube = _youtube_client()
    me = youtube.channels().list(part="id", mine=True).execute()
    items = me.get("items", [])
    if not items:
        return []
    channel_id = items[0]["id"]

    resp = youtube.commentThreads().list(
        part="snippet",
        allThreadsRelatedToChannelId=channel_id,
        maxResults=min(max_results, 100),
        order="time",
    ).execute()

    results: list[dict[str, Any]] = []
    for thread in resp.get("items", []):
        top = thread["snippet"]["topLevelComment"]["snippet"]
        results.append({
            "thread_id": thread["id"],
            "video_id": top.get("videoId"),
            "author": top.get("authorDisplayName"),
            "text": top.get("textDisplay"),
            "likes": top.get("likeCount", 0),
            "published_at": top.get("publishedAt"),
        })
    return results
