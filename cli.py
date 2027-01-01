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


def cmd_research(args: argparse.Namespace) -> None:
    from src.content_workflow import (
        RESEARCH_CACHE_PATH,
        fetch_youtube_autocomplete,
        load_or_refresh_research,
    )
    from src.youtube_manager import fetch_trending_videos

    cfg = load_config()
    sources = cfg.get("sources", {})
    yt_cfg = sources.get("youtube_research", {})
    formats = ["short", "long"] if args.format == "both" else [args.format]

    if args.query:
        saved_payload: dict[str, Any] = {}
        for fmt in formats:
            saved_payload[fmt] = fetch_trending_videos(
                queries=[args.query],
                video_format=fmt,
                days_back=args.days,
                max_results_per_query=int(yt_cfg.get("max_results_per_query", 12)),
                max_queries=1,
                max_duration_sec=int(yt_cfg.get("max_duration_sec", 90)),
                min_long_duration_sec=int(yt_cfg.get("min_long_duration_sec", 180)),
            )
        saved_payload["search_trends"] = fetch_youtube_autocomplete([args.query], limit_per_seed=4)
        status_note = f"Live custom query: '{args.query}' (cache untouched)"
    else:
        saved_payload, refreshed = load_or_refresh_research(cfg, force_refresh=args.refresh, days_back=args.days)
        tag = "Refreshed from YouTube API" if refreshed else "Loaded from 7-day cache (0 quota)"
        status_note = (
            f"{tag} | Updated: {saved_payload.get('updated_at_ist', '-')} | "
            f"Next refresh: {saved_payload.get('next_refresh_ist', '-')}"
        )

    console.print(f"[dim]{status_note}[/dim]")
    for fmt in formats:
        videos = list(saved_payload.get(fmt, []))[: args.limit]
        label = "Shorts" if fmt == "short" else "Long-Form"
        table = Table(title=f"YouTube {label} Research (Last {args.days} Days — Ranked by Views/Day)")
        table.add_column("#", style="cyan", width=3)
        table.add_column("Views", justify="right", width=10)
        table.add_column("Views/Day", style="green", justify="right", width=10)
        table.add_column("Len", justify="right", width=6)
        table.add_column("Topic")
        for idx, item in enumerate(videos, 1):
            d = item["duration_sec"]
            dur_str = f"{d}s" if fmt == "short" else f"{d // 60}:{d % 60:02d}"
            table.add_row(
                str(idx),
                f"{item['views']:,}",
                f"{item['views_per_day']:,.0f}",
                dur_str,
                item["title"],
            )
        console.print(table)

    trends = list(saved_payload.get("search_trends", []))
    if trends:
        t_table = Table(title="Rising YouTube Search Queries (Autocomplete)")
        t_table.add_column("#", style="cyan", width=3)
        t_table.add_column("Search Topic")
        for idx, t in enumerate(trends[: args.limit], 1):
            t_table.add_row(str(idx), t["title"])
        console.print(t_table)

    if not args.query:
        console.print(f"[dim]Cache file: {RESEARCH_CACHE_PATH}[/dim]")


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
    table.add_column("Publish (IST)")
    table.add_column("Topic")
    for e in entries:
        table.add_row(e["date"], e["weekday"], e["format"].upper(), e.get("publish_at_ist") or e["publish_at_utc"], e["topic"])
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
            topics = discover_topics(cfg, limit=1, save_to_queue=True, video_format=args.format)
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
    topics = discover_topics(cfg, limit=args.count, save_to_queue=True, video_format=args.format)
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
    from src.youtube_manager import fetch_recent_titles, get_or_create_playlist, upload_video

    cfg = load_config()
    topic = args.topic
    summary = args.summary or ""
    if not topic:
        recent_titles: list[str] = []
        try:
            recent_titles = fetch_recent_titles(max_results=50)
        except Exception as exc:
            console.print(f"[dim]Note: could not check recent YouTube titles for dedupe ({exc})[/dim]")
        topics = discover_topics(cfg, limit=1, save_to_queue=True, exclude_titles=recent_titles, video_format=args.format)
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

    playlist_id = args.playlist_id
    if not playlist_id and not getattr(args, "no_playlist", False):
        ch = cfg.get("channel", {})
        pl_title = ch.get(
            "long_playlist_title" if args.format == "long" else "short_playlist_title",
            f"AI & Tech {'Tutorials' if args.format == 'long' else 'Shorts'} | {ch.get('name', 'DigitalAIAcademy')}",
        )
        pl_desc = (
            f"Automated {'in-depth AI & Tech tutorials' if args.format == 'long' else 'daily bite-sized AI & Tech Shorts'} "
            f"by {ch.get('name', 'DigitalAIAcademy')}."
        )
        try:
            playlist_id = get_or_create_playlist(pl_title, pl_desc, privacy_status="public")
        except Exception as exc:
            console.print(f"[yellow]Note: playlist lookup skipped ({exc})[/yellow]")

    console.print(f"[bold green]Build complete![/bold green] Uploading as [yellow]{args.privacy}[/yellow]...")
    meta_path = OUTPUT_DIR / meta["id"] / "metadata.json"
    res = upload_video(
        metadata_path=meta_path,
        privacy_status=args.privacy,
        publish_at_utc=args.publish_at,
        playlist_id=playlist_id,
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


def cmd_course_status(args: argparse.Namespace) -> None:
    from src.course_manager import course_progress_summary

    load_config()
    summary = course_progress_summary(module_filter=args.module)
    table = Table(title=f"{summary['course_title']} — Progress")
    table.add_column("Mod", style="cyan", width=4)
    table.add_column("Week", style="magenta", width=8)
    table.add_column("Module Title")
    table.add_column("Lessons", justify="right", width=7)
    table.add_column("Long Done", style="green", justify="right", width=9)
    table.add_column("Short Done", style="yellow", justify="right", width=10)
    for r in summary["modules"]:
        table.add_row(
            str(r["module_number"]),
            r["week"],
            r["title"],
            str(r["total"]),
            f"{r['long_done']}/{r['total']}",
            f"{r['short_done']}/{r['total']}",
        )
    console.print(table)
    console.print(
        f"[bold]Totals:[/bold] {summary['total_lessons']} lessons | "
        f"Long published: [green]{summary['long_published']}[/green] | "
        f"Short published: [yellow]{summary['short_published']}[/yellow]"
    )
    if summary["next_long"]:
        nl = summary["next_long"]
        console.print(f"  Next Long:  #{nl['lesson_number']:02d} — {nl['topic']} (Module {nl['module_number']}, {nl['week']})")
    if summary["next_short"]:
        ns = summary["next_short"]
        console.print(f"  Next Short: #{ns['lesson_number']:02d} — {ns['topic']} (Module {ns['module_number']}, {ns['week']})")


def _resolve_course_lesson(lesson_arg: int | None, module_arg: int | None, fmt: str, remote_titles: list[str] | None = None):
    from src.course_manager import get_lesson, get_next_lesson

    if lesson_arg is not None:
        return get_lesson(lesson_arg)
    return get_next_lesson(video_format=fmt, module_number=module_arg, remote_titles=remote_titles)


def cmd_course_build(args: argparse.Namespace) -> None:
    from src.course_manager import generate_course_script, mark_lesson_built

    cfg = load_config()
    lesson = _resolve_course_lesson(args.lesson, args.module, args.format)
    if not lesson:
        console.print("[green]All lessons in the selected scope are already completed![/green]")
        return

    script = generate_course_script(lesson, cfg, video_format=args.format, backend=args.backend)
    script_path = save_script_to_stage(script, stage="drafts")
    console.print(f"[cyan]Building ML {args.format.upper()}[/cyan]: {script['title']} (backend={script['backend']})")
    meta = build_video(script, cfg, use_stock=args.use_stock)
    if script_path.exists() and script_path.parent.name == "drafts":
        move_queue_item(script_path, "ready")
    mark_lesson_built(lesson["lesson_number"], args.format, str(OUTPUT_DIR / meta["id"]))

    console.print("[bold green]Tutorial build complete![/bold green]")
    console.print(f"  Lesson:     #{lesson['lesson_number']:02d} (Module {lesson['module_number']}, {lesson['week']})")
    console.print(f"  Video:      {meta['video_path']}")
    console.print(f"  Thumbnail:  {meta['thumbnail_path']}")
    console.print(f"  Captions:   {meta['captions_srt_path']}")
    console.print(f"  Duration:   {meta['duration_sec']}s ({meta['resolution']})")
    console.print(f"  TTS / Vis:  {', '.join(meta['tts_engines'])} / {', '.join(meta['visual_modes'])}")


def cmd_course_run(args: argparse.Namespace) -> None:
    from src.course_manager import (
        LONG_PLAYLIST_TITLE,
        SHORT_PLAYLIST_TITLE,
        generate_course_script,
        load_state,
        mark_lesson_published,
    )
    from src.youtube_manager import fetch_recent_titles, get_or_create_playlist, upload_video

    cfg = load_config()
    recent_titles: list[str] = []
    try:
        recent_titles = fetch_recent_titles(max_results=50)
    except Exception as exc:
        console.print(f"[dim]Note: could not check recent YouTube titles ({exc})[/dim]")

    lesson = _resolve_course_lesson(args.lesson, args.module, args.format, remote_titles=recent_titles)
    if not lesson:
        console.print("[green]All lessons in the 12-week ML course are already published for this format![/green]")
        return

    script = generate_course_script(lesson, cfg, video_format=args.format, backend=args.backend)
    script_path = save_script_to_stage(script, stage="drafts")
    console.print(f"[cyan]Building ML {args.format.upper()}[/cyan]: {script['title']} (backend={script['backend']})")
    meta = build_video(script, cfg, use_stock=args.use_stock)
    if script_path.exists() and script_path.parent.name == "drafts":
        script_path = move_queue_item(script_path, "ready")

    playlist_id = args.playlist_id
    if not playlist_id and not args.no_playlist:
        state = load_state()
        playlist_id = state.get("playlists", {}).get(args.format)
        if not playlist_id:
            pl_title = LONG_PLAYLIST_TITLE if args.format == "long" else SHORT_PLAYLIST_TITLE
            pl_desc = (
                "Complete 12-week Machine Learning study tutorial series by DigitalAIAcademy — "
                "covering AI/ML foundations, Python, Math & Stats, Preprocessing, Regression, Classification, "
                "Unsupervised Learning, Optimization, Deep Learning, Transformers, Advanced Apps, and 8 Practical Projects."
            )
            try:
                playlist_id = get_or_create_playlist(pl_title, pl_desc, privacy_status="public")
            except Exception as exc:
                console.print(f"[yellow]Note: playlist setup skipped ({exc})[/yellow]")

    console.print(f"[bold green]Build complete![/bold green] Uploading as [yellow]{args.privacy}[/yellow]...")
    meta_path = OUTPUT_DIR / meta["id"] / "metadata.json"
    res = upload_video(
        metadata_path=meta_path,
        privacy_status=args.privacy,
        publish_at_utc=args.publish_at,
        playlist_id=playlist_id,
    )
    if script_path.exists() and script_path.parent.name == "ready":
        move_queue_item(script_path, "published")
    mark_lesson_published(
        lesson_number=lesson["lesson_number"],
        video_format=args.format,
        video_id=res["video_id"],
        url=res["url"],
        title=script["title"],
        playlist_id=playlist_id,
    )
    console.print(f"[bold green]Published Lesson #{lesson['lesson_number']:02d}:[/bold green] {res['url']} (privacy={res['privacy']})")


def cmd_course_batch(args: argparse.Namespace) -> None:
    from src.course_manager import generate_course_script, mark_lesson_built

    cfg = load_config()
    built_nums: set[int] = set()
    for i in range(args.count):
        if args.upload:
            ns = argparse.Namespace(
                lesson=None,
                module=args.module,
                format=args.format,
                backend=args.backend,
                privacy=args.privacy,
                publish_at=None,
                playlist_id=None,
                no_playlist=args.no_playlist,
                use_stock=args.use_stock,
            )
            cmd_course_run(ns)
        else:
            from src.course_manager import load_course

            course = load_course()
            target = None
            for l in course["lessons"]:
                if args.module is not None and int(l["module_number"]) != int(args.module):
                    continue
                if int(l["lesson_number"]) in built_nums:
                    continue
                target = l
                break
            if not target:
                console.print("[green]No more lessons left in selected scope.[/green]")
                break
            built_nums.add(int(target["lesson_number"]))
            console.rule(f"[cyan]Course Batch {i + 1}/{args.count} — Lesson #{target['lesson_number']:02d}[/cyan]")
            script = generate_course_script(target, cfg, video_format=args.format, backend=args.backend)
            sp = save_script_to_stage(script, stage="drafts")
            meta = build_video(script, cfg, use_stock=args.use_stock)
            if sp.exists() and sp.parent.name == "drafts":
                move_queue_item(sp, "ready")
            mark_lesson_built(target["lesson_number"], args.format, str(OUTPUT_DIR / meta["id"]))
            console.print(f"[green]Built:[/green] {meta['video_path']} ({meta['duration_sec']}s)")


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

    p_res = sub.add_parser("research", help="Pull breakout Shorts & Long-form videos (last 10 days, 7-day cache)")
    p_res.add_argument("--format", choices=["short", "long", "both"], default="both")
    p_res.add_argument("--days", type=int, default=10)
    p_res.add_argument("--query", default="", help="Optional single query override")
    p_res.add_argument("--limit", type=int, default=10)
    p_res.add_argument("--refresh", action="store_true", help="Force-refresh the 7-day research cache now")
    p_res.set_defaults(func=cmd_research)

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
    p_run.add_argument("--no-playlist", action="store_true")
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

    p_cs = sub.add_parser("course-status", help="Show 12-week ML tutorial course progress")
    p_cs.add_argument("--module", type=int, default=None, help="Filter to module 1-12")
    p_cs.set_defaults(func=cmd_course_status)

    p_cb = sub.add_parser("course-build", help="Build a 12-week ML tutorial lesson (no upload)")
    p_cb.add_argument("--lesson", type=int, default=None, help="Specific lesson number (1-130)")
    p_cb.add_argument("--module", type=int, default=None, help="Next lesson inside module (1-12)")
    p_cb.add_argument("--format", choices=["long", "short"], default="long")
    p_cb.add_argument("--backend", choices=["auto", "gemini", "ollama", "template"], default="auto")
    p_cb.add_argument("--use-stock", action="store_true", help="Overlay Pexels stock footage instead of educational slides")
    p_cb.set_defaults(func=cmd_course_build)

    p_cr = sub.add_parser("course-run", help="Build and upload the next ML tutorial lesson to YouTube")
    p_cr.add_argument("--lesson", type=int, default=None, help="Specific lesson number (1-130)")
    p_cr.add_argument("--module", type=int, default=None, help="Next lesson inside module (1-12)")
    p_cr.add_argument("--format", choices=["long", "short"], default="long")
    p_cr.add_argument("--backend", choices=["auto", "gemini", "ollama", "template"], default="auto")
    p_cr.add_argument("--privacy", choices=["private", "unlisted", "public"], default="public")
    p_cr.add_argument("--publish-at", default=None, help="ISO UTC schedule e.g. 2027-01-01T14:00:00Z")
    p_cr.add_argument("--playlist-id", default=None)
    p_cr.add_argument("--no-playlist", action="store_true")
    p_cr.add_argument("--use-stock", action="store_true")
    p_cr.set_defaults(func=cmd_course_run)

    p_cbt = sub.add_parser("course-batch", help="Batch-build (and optionally upload) multiple ML lessons")
    p_cbt.add_argument("--count", type=int, default=3)
    p_cbt.add_argument("--module", type=int, default=None, help="Limit to module 1-12")
    p_cbt.add_argument("--format", choices=["long", "short"], default="long")
    p_cbt.add_argument("--backend", choices=["auto", "gemini", "ollama", "template"], default="auto")
    p_cbt.add_argument("--upload", action="store_true")
    p_cbt.add_argument("--privacy", choices=["private", "unlisted", "public"], default="private")
    p_cbt.add_argument("--no-playlist", action="store_true")
    p_cbt.add_argument("--use-stock", action="store_true")
    p_cbt.set_defaults(func=cmd_course_batch)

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
