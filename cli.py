"""Unified CLI for the Free Tech & AI YouTube Automation Pipeline."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from rich.console import Console
from rich.table import Table

from src.config import OUTPUT_DIR, QUEUE_DIR, load_config
from src.content_workflow import (
    discover_topics,
    generate_content_calendar,
    move_queue_item,
    queue_status,
    save_script_to_stage,
)
from src.script_generator import generate_script
from src.video_renderer import build_video

console = Console()


def cmd_ideas(args: argparse.Namespace) -> None:
    cfg = load_config()
    topics = discover_topics(cfg, limit=args.limit, save_to_queue=True)
    table = Table(title="Tech & AI Topic Ideas", show_lines=False)
    table.add_column("#", style="cyan", width=3)
    table.add_column("Source", style="magenta", width=22)
    table.add_column("Title", style="white")
    for idx, t in enumerate(topics, start=1):
        table.add_row(str(idx), t.get("source", ""), t["title"])
    console.print(table)


def cmd_calendar(args: argparse.Namespace) -> None:
    cfg = load_config()
    path = generate_content_calendar(cfg, days=args.days)
    entries = json.loads(path.read_text(encoding="utf-8"))
    table = Table(title=f"Content Calendar ({path.name})")
    table.add_column("Date", style="cyan")
    table.add_column("Day")
    table.add_column("Format", style="green")
    table.add_column("Publish (UTC)")
    table.add_column("Topic")
    for e in entries:
        table.add_row(e["date"], e["weekday"], e["format"].upper(), e["publish_at_utc"], e["topic"])
    console.print(table)
    console.print(f"[dim]Saved calendar to: {path}[/dim]")


def cmd_script(args: argparse.Namespace) -> None:
    cfg = load_config()
    script = generate_script(
        topic=args.topic,
        cfg=cfg,
        video_format=args.format,
        summary=args.summary or "",
        backend=args.backend,
    )
    out = save_script_to_stage(script, stage="drafts")
    console.print(f"[green]Script drafted[/green] ({script['backend']}, {len(script['scenes'])} scenes): {out}")


def cmd_build(args: argparse.Namespace) -> None:
    cfg = load_config()
    script_path: Path | None = None

    if args.script:
        script_path = Path(args.script)
        script = json.loads(script_path.read_text(encoding="utf-8"))
    else:
        topic = args.topic
        summary = args.summary or ""
        if not topic:
            topics = discover_topics(cfg, limit=1, save_to_queue=True)
            topic = topics[0]["title"]
            summary = topics[0].get("summary", "")
        script = generate_script(
            topic=topic,
            cfg=cfg,
            video_format=args.format,
            summary=summary,
            backend=args.backend,
        )
        script_path = save_script_to_stage(script, stage="drafts")

    console.print(f"[cyan]Building {script['format'].upper()}[/cyan]: {script['title']}")
    meta = build_video(script, cfg, use_stock=not args.no_stock)
    if script_path and script_path.exists() and script_path.parent.name == "drafts":
        move_queue_item(script_path, "ready")

    console.print("[bold green]Build complete![/bold green]")
    console.print(f"  Video:      {meta['video_path']}")
    console.print(f"  Thumbnail:  {meta['thumbnail_path']}")
    console.print(f"  Captions:   {meta['captions_srt_path']}")
    console.print(f"  Duration:   {meta['duration_sec']}s ({meta['resolution']})")
    console.print(f"  TTS / Vis:  {', '.join(meta['tts_engines'])} / {', '.join(meta['visual_modes'])}")


def cmd_batch(args: argparse.Namespace) -> None:
    cfg = load_config()
    topics = discover_topics(cfg, limit=args.count, save_to_queue=True)
    for idx, topic in enumerate(topics[: args.count], start=1):
        console.rule(f"[cyan]Batch {idx}/{args.count}[/cyan]")
        script = generate_script(
            topic=topic["title"],
            cfg=cfg,
            video_format=args.format,
            summary=topic.get("summary", ""),
            backend=args.backend,
        )
        draft_path = save_script_to_stage(script, stage="drafts")
        meta = build_video(script, cfg, use_stock=not args.no_stock)
        move_queue_item(draft_path, "ready")
        console.print(f"[green]Built:[/green] {meta['video_path']} ({meta['duration_sec']}s)")


def cmd_run(args: argparse.Namespace) -> None:
    from src.youtube_manager import fetch_recent_titles, upload_video

    cfg = load_config()
    topic = args.topic
    summary = args.summary or ""
    if not topic:
        recent_titles: list[str] = []
        try:
            recent_titles = fetch_recent_titles(max_results=50)
        except Exception as exc:
            console.print(f"[dim]Note: could not check recent YouTube titles for dedupe ({exc})[/dim]")
        topics = discover_topics(cfg, limit=1, save_to_queue=True, exclude_titles=recent_titles)
        topic = topics[0]["title"]
        summary = topics[0].get("summary", "")

    script = generate_script(
        topic=topic,
        cfg=cfg,
        video_format=args.format,
        summary=summary,
        backend=args.backend,
    )
    script_path = save_script_to_stage(script, stage="drafts")
    console.print(f"[cyan]Building {script['format'].upper()}[/cyan]: {script['title']} (backend={script['backend']})")
    meta = build_video(script, cfg, use_stock=not args.no_stock)
    if script_path.exists() and script_path.parent.name == "drafts":
        script_path = move_queue_item(script_path, "ready")

    console.print(f"[bold green]Build complete![/bold green] Uploading as [yellow]{args.privacy}[/yellow]...")
    meta_path = OUTPUT_DIR / meta["id"] / "metadata.json"
    res = upload_video(
        metadata_path=meta_path,
        privacy_status=args.privacy,
        publish_at_utc=args.publish_at,
        playlist_id=args.playlist_id,
    )
    if script_path.exists() and script_path.parent.name == "ready":
        move_queue_item(script_path, "published")
    console.print(f"[bold green]Published:[/bold green] {res['url']} (privacy={res['privacy']})")


def cmd_upload(args: argparse.Namespace) -> None:
    load_config()
    from src.youtube_manager import upload_video

    res = upload_video(
        metadata_path=Path(args.metadata),
        privacy_status=args.privacy,
        publish_at_utc=args.publish_at,
        playlist_id=args.playlist_id,
    )
    console.print(f"[bold green]Uploaded:[/bold green] {res['url']} (privacy={res['privacy']})")


def cmd_analytics(args: argparse.Namespace) -> None:
    load_config()
    from src.youtube_manager import fetch_analytics

    data = fetch_analytics(days=args.days)
    console.print(f"[cyan]Analytics[/cyan] ({data['period_start']} → {data['period_end']})")
    console.print(json.dumps(data["metrics"], indent=2))


def cmd_comments(args: argparse.Namespace) -> None:
    load_config()
    from src.youtube_manager import fetch_recent_comments

    comments = fetch_recent_comments(max_results=args.max)
    out = QUEUE_DIR / "ideas" / "recent_comments.json"
    out.write_text(json.dumps(comments, indent=2, ensure_ascii=False), encoding="utf-8")
    console.print(f"[green]Fetched {len(comments)} comments[/green] → {out}")


def cmd_status(_args: argparse.Namespace) -> None:
    load_config()
    st = queue_status()
    table = Table(title="Pipeline Queue Status")
    table.add_column("Stage", style="cyan")
    table.add_column("Count", style="green")
    table.add_column("Items")
    for stage, files in st.items():
        preview = ", ".join(files[:3]) + (f" (+{len(files) - 3} more)" if len(files) > 3 else "")
        table.add_row(stage, str(len(files)), preview or "-")
    built = sorted(p.name for p in OUTPUT_DIR.iterdir() if p.is_dir() and (p / "final.mp4").exists())
    table.add_row("output (mp4)", str(len(built)), ", ".join(built[:3]) or "-")
    console.print(table)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Free Tech & AI YouTube Automation CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_ideas = sub.add_parser("ideas", help="Discover trending Tech & AI topic ideas")
    p_ideas.add_argument("--limit", type=int, default=12)
    p_ideas.set_defaults(func=cmd_ideas)

    p_cal = sub.add_parser("calendar", help="Generate a Shorts + Long-form content calendar")
    p_cal.add_argument("--days", type=int, default=7)
    p_cal.set_defaults(func=cmd_calendar)

    p_script = sub.add_parser("script", help="Generate a structured script JSON in queue/drafts")
    p_script.add_argument("--topic", required=True)
    p_script.add_argument("--summary", default="")
    p_script.add_argument("--format", choices=["short", "long"], default="short")
    p_script.add_argument("--backend", choices=["auto", "gemini", "ollama", "template"], default="auto")
    p_script.set_defaults(func=cmd_script)

    p_build = sub.add_parser("build", help="Run full pipeline: script → TTS → captions → video → thumbnail")
    p_build.add_argument("--topic", default="")
    p_build.add_argument("--summary", default="")
    p_build.add_argument("--script", default="", help="Path to an existing script JSON")
    p_build.add_argument("--format", choices=["short", "long"], default="short")
    p_build.add_argument("--backend", choices=["auto", "gemini", "ollama", "template"], default="auto")
    p_build.add_argument("--no-stock", action="store_true", help="Always use built-in cyber/tech slide visuals")
    p_build.set_defaults(func=cmd_build)

    p_batch = sub.add_parser("batch", help="Batch-build multiple videos from discovered topics")
    p_batch.add_argument("--count", type=int, default=2)
    p_batch.add_argument("--format", choices=["short", "long"], default="short")
    p_batch.add_argument("--backend", choices=["auto", "gemini", "ollama", "template"], default="auto")
    p_batch.add_argument("--no-stock", action="store_true")
    p_batch.set_defaults(func=cmd_batch)

    p_run = sub.add_parser("run", help="Build a video and immediately upload it to YouTube")
    p_run.add_argument("--topic", default="")
    p_run.add_argument("--summary", default="")
    p_run.add_argument("--format", choices=["short", "long"], default="short")
    p_run.add_argument("--backend", choices=["auto", "gemini", "ollama", "template"], default="auto")
    p_run.add_argument("--no-stock", action="store_true")
    p_run.add_argument("--privacy", choices=["private", "unlisted", "public"], default="public")
    p_run.add_argument("--publish-at", default=None, help="ISO UTC schedule e.g. 2026-12-31T14:00:00Z")
    p_run.add_argument("--playlist-id", default=None)
    p_run.set_defaults(func=cmd_run)

    p_up = sub.add_parser("upload", help="Upload built video via YouTube Data API v3")
    p_up.add_argument("--metadata", required=True, help="Path to output/<id>/metadata.json")
    p_up.add_argument("--privacy", choices=["private", "unlisted", "public"], default=None)
    p_up.add_argument("--publish-at", default=None, help="ISO UTC schedule e.g. 2026-12-31T14:00:00Z")
    p_up.add_argument("--playlist-id", default=None)
    p_up.set_defaults(func=cmd_upload)

    p_an = sub.add_parser("analytics", help="Fetch YouTube channel analytics summary")
    p_an.add_argument("--days", type=int, default=28)
    p_an.set_defaults(func=cmd_analytics)

    p_cm = sub.add_parser("comments", help="Fetch recent channel comments to queue/ideas/")
    p_cm.add_argument("--max", type=int, default=20)
    p_cm.set_defaults(func=cmd_comments)

    p_st = sub.add_parser("status", help="Show queue and output build status")
    p_st.set_defaults(func=cmd_status)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
