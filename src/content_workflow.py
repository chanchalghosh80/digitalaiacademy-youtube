"""Topic discovery, content queue management, and weekly calendar generation."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from html import unescape
from pathlib import Path
from typing import Any
import re

import requests

from .config import IST, QUEUE_DIR, ensure_directories, now_ist, slugify

CURATED_TOPICS = [
    {
        "title": "Why AI Agents Are Replacing Traditional Apps in 2026",
        "summary": "Multi-step AI agents can browse, code, call APIs, and finish full workflows instead of just chatting.",
        "source": "Curated Tech & AI Bank",
        "category": "AI Agents",
        "url": "",
    },
    {
        "title": "How Local LLMs Run Fast on Everyday Laptops",
        "summary": "Quantization, smaller architectures, and NPU acceleration now let you run capable AI privately offline.",
        "source": "Curated Tech & AI Bank",
        "category": "Local AI",
        "url": "",
    },
    {
        "title": "3 Free AI Tools That Save Developers Hours Every Week",
        "summary": "From coding assistants to automated transcription and local voice synthesis, free stacks rival paid tools.",
        "source": "Curated Tech & AI Bank",
        "category": "Developer Tools",
        "url": "",
    },
    {
        "title": "The Hidden Architecture Behind Real-Time Voice AI",
        "summary": "Low-latency streaming audio models combine speech detection, token streaming, and neural synthesis.",
        "source": "Curated Tech & AI Bank",
        "category": "Voice AI",
        "url": "",
    },
    {
        "title": "RAG vs Long Context: Which AI Memory Wins?",
        "summary": "Retrieval-augmented generation cuts cost and grounds answers, while huge context windows handle whole repos.",
        "source": "Curated Tech & AI Bank",
        "category": "AI Engineering",
        "url": "",
    },
    {
        "title": "How Open-Source AI Models Caught Up to Frontier Labs",
        "summary": "Synthetic data, efficient post-training, and community benchmarks dramatically lowered the training barrier.",
        "source": "Curated Tech & AI Bank",
        "category": "Open Source AI",
        "url": "",
    },
    {
        "title": "AI Chips Explained: GPU vs TPU vs NPU in Plain English",
        "summary": "Why matrix math throughput and memory bandwidth matter more than raw CPU clock speed for AI workloads.",
        "source": "Curated Tech & AI Bank",
        "category": "Hardware",
        "url": "",
    },
    {
        "title": "5 Prompting Mistakes That Ruin Your AI Coding Output",
        "summary": "Missing constraints, skipping verification criteria, and huge vague asks lead to hallucinated code.",
        "source": "Curated Tech & AI Bank",
        "category": "Productivity",
        "url": "",
    },
]

AI_TECH_KEYWORDS = (
    "ai", "llm", "gpt", "gemini", "claude", "model", "agent", "chip", "gpu",
    "nvidia", "robot", "open source", "neural", "automation", "python", "code",
    "developer", "startup", "quantum", "apple", "google", "microsoft", "meta",
    "openai", "anthropic", "deepseek", "llama", "mistral", "software", "tech",
)


def _strip_html(text: str) -> str:
    clean = re.sub(r"<[^>]+>", " ", unescape(text or ""))
    return re.sub(r"\s+", " ", clean).strip()


def _parse_feed_xml(xml_text: str, source_name: str, limit: int = 8) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    root = ET.fromstring(xml_text)

    # RSS 2.0
    for node in root.findall(".//item")[:limit]:
        title = _strip_html(node.findtext("title") or "")
        desc = _strip_html(node.findtext("description") or "")
        link = (node.findtext("link") or "").strip()
        if title:
            items.append({
                "title": title,
                "summary": desc[:260],
                "source": source_name,
                "category": "Tech & AI News",
                "url": link,
            })

    # Atom fallback
    if not items:
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        for entry in root.findall(".//atom:entry", ns)[:limit]:
            title = _strip_html(entry.findtext("atom:title", default="", namespaces=ns))
            summary = _strip_html(
                entry.findtext("atom:summary", default="", namespaces=ns)
                or entry.findtext("atom:content", default="", namespaces=ns)
            )
            link_el = entry.find("atom:link", ns)
            link = link_el.attrib.get("href", "") if link_el is not None else ""
            if title:
                items.append({
                    "title": title,
                    "summary": summary[:260],
                    "source": source_name,
                    "category": "Tech & AI News",
                    "url": link,
                })
    return items


def fetch_youtube_autocomplete(seeds: list[str], limit_per_seed: int = 4) -> list[dict[str, Any]]:
    """Fetch rising YouTube search suggestions for free (0 API quota)."""
    topics: list[dict[str, Any]] = []
    seen: set[str] = set()
    headers = {"User-Agent": "Mozilla/5.0"}
    for seed in seeds:
        try:
            r = requests.get(
                "https://suggestqueries.google.com/complete/search",
                params={"client": "firefox", "ds": "yt", "q": seed},
                headers=headers,
                timeout=6,
            )
            if not r.ok:
                continue
            payload = r.json()
            suggestions = payload[1] if isinstance(payload, list) and len(payload) > 1 else []
            added = 0
            for raw in suggestions:
                phrase = str(raw).strip()
                key = phrase.lower()
                if not phrase or key == seed.strip().lower() or key in seen:
                    continue
                if len(phrase.split()) < 3:
                    continue
                seen.add(key)
                topics.append({
                    "title": phrase.title(),
                    "summary": f"Rising YouTube search query related to '{seed}'. Teach it clearly in under 60 seconds.",
                    "source": "YT Search Trends",
                    "category": "Search Trend",
                    "url": "",
                })
                added += 1
                if added >= limit_per_seed:
                    break
        except Exception:
            continue
    return topics


def fetch_hacker_news_topics(limit: int = 12) -> list[dict[str, Any]]:
    """Fetch top Tech & AI stories from the free public Hacker News API."""
    topics: list[dict[str, Any]] = []
    resp = requests.get(
        "https://hacker-news.firebaseio.com/v0/topstories.json",
        timeout=8,
    )
    resp.raise_for_status()
    story_ids = resp.json()[: max(limit * 3, 25)]

    for sid in story_ids:
        if len(topics) >= limit:
            break
        s_resp = requests.get(
            f"https://hacker-news.firebaseio.com/v0/item/{sid}.json",
            timeout=5,
        )
        if not s_resp.ok:
            continue
        data = s_resp.json() or {}
        title = (data.get("title") or "").strip()
        if not title:
            continue
        lower = title.lower()
        if any(k in lower for k in AI_TECH_KEYWORDS):
            topics.append({
                "title": title,
                "summary": f"Trending on Hacker News with {data.get('score', 0)} points.",
                "source": "Hacker News",
                "category": "Trending Tech",
                "url": data.get("url", f"https://news.ycombinator.com/item?id={sid}"),
            })
    return topics


_STOPWORDS = {
    "a", "an", "the", "to", "in", "on", "of", "for", "and", "or", "is", "are",
    "was", "were", "be", "your", "you", "how", "why", "what", "with", "from",
    "that", "this", "its", "it", "get", "new", "now", "way", "ways", "more",
    "shorts", "ai", "tech", "about", "into", "will", "can", "just", "over",
}


def _topic_tokens(text: str) -> set[str]:
    """Normalize a title/topic into meaningful lowercase keywords for deduplication."""
    cleaned = re.sub(r"#\w+", " ", (text or "").lower())
    words = re.findall(r"[a-z0-9]{2,}", cleaned)
    return {w for w in words if w not in _STOPWORDS}


def _is_duplicate_topic(candidate: str, used_titles: list[str]) -> bool:
    """Return True if candidate matches or strongly overlaps any previously used title."""
    cand_norm = re.sub(r"\W+", " ", candidate.lower()).strip()
    cand_tokens = _topic_tokens(candidate)
    if not cand_norm:
        return True
    for used in used_titles:
        used_norm = re.sub(r"\W+", " ", used.lower()).strip()
        if not used_norm:
            continue
        if cand_norm == used_norm:
            return True
        used_tokens = _topic_tokens(used)
        if cand_tokens and used_tokens:
            overlap = cand_tokens & used_tokens
            if len(overlap) >= 2 and (len(overlap) / min(len(cand_tokens), len(used_tokens))) >= 0.55:
                return True
    return False


def _load_local_used_titles() -> list[str]:
    """Collect topic/title strings already in queue/published and queue/ready."""
    used: list[str] = []
    for stage in ("published", "ready"):
        stage_dir = QUEUE_DIR / stage
        if not stage_dir.exists():
            continue
        for p in stage_dir.glob("*.json"):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                for key in ("topic", "title"):
                    val = str(data.get(key) or "").strip()
                    if val:
                        used.append(val)
            except Exception:
                continue
    return used


RESEARCH_CACHE_PATH = QUEUE_DIR / "ideas" / "research_cache.json"


def load_or_refresh_research(
    cfg: dict[str, Any],
    force_refresh: bool = False,
    days_back: int | None = None,
) -> tuple[dict[str, Any], bool]:
    """Return (research_payload, refreshed_now) using a 7-day cache to save YouTube API quota."""
    ensure_directories()
    sources = cfg.get("sources", {})
    yt_cfg = sources.get("youtube_research", {})
    refresh_days = max(1, int(yt_cfg.get("refresh_every_days", 7)))
    target_days = int(days_back if days_back is not None else yt_cfg.get("days_back", 60))

    if not force_refresh and RESEARCH_CACHE_PATH.exists():
        try:
            cached = json.loads(RESEARCH_CACHE_PATH.read_text(encoding="utf-8"))
            updated_raw = str(cached.get("updated_at_utc") or "")
            if updated_raw:
                updated_dt = datetime.fromisoformat(updated_raw.replace("Z", "+00:00"))
                age_days = (datetime.now(timezone.utc) - updated_dt).total_seconds() / 86400.0
                if age_days < refresh_days and int(cached.get("days_back", target_days)) == target_days:
                    return cached, False
        except Exception:
            pass

    from .youtube_manager import fetch_trending_videos

    short_queries = list(yt_cfg.get("queries", []))
    long_queries = list(yt_cfg.get("long_queries", [])) or short_queries
    max_per_q = int(yt_cfg.get("max_results_per_query", 12))
    max_q = int(yt_cfg.get("max_queries_per_run", 2))
    max_short_dur = int(yt_cfg.get("max_duration_sec", 90))
    min_long_dur = int(yt_cfg.get("min_long_duration_sec", 180))

    shorts = fetch_trending_videos(
        queries=short_queries,
        video_format="short",
        days_back=target_days,
        max_results_per_query=max_per_q,
        max_queries=max_q,
        max_duration_sec=max_short_dur,
    )
    longs = fetch_trending_videos(
        queries=long_queries,
        video_format="long",
        days_back=target_days,
        max_results_per_query=max_per_q,
        max_queries=max_q,
        min_long_duration_sec=min_long_dur,
    )
    seeds = list(sources.get("autocomplete_seeds", []))
    trends = fetch_youtube_autocomplete(seeds, limit_per_seed=4) if seeds else []

    now_utc = datetime.now(timezone.utc)
    now_local = now_ist()
    next_due_ist = now_local + timedelta(days=refresh_days)
    payload = {
        "updated_at_utc": now_utc.isoformat().replace("+00:00", "Z"),
        "updated_at_ist": now_local.strftime("%Y-%m-%d %H:%M IST"),
        "next_refresh_ist": next_due_ist.strftime("%Y-%m-%d %H:%M IST"),
        "refresh_every_days": refresh_days,
        "days_back": target_days,
        "short": shorts,
        "long": longs,
        "search_trends": trends,
    }
    RESEARCH_CACHE_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return payload, True


def discover_topics(
    cfg: dict[str, Any],
    limit: int = 12,
    save_to_queue: bool = True,
    exclude_titles: list[str] | None = None,
    use_youtube_research: bool = True,
    video_format: str = "short",
) -> list[dict[str, Any]]:
    """Discover fresh Tech & AI topics: YT Research (Shorts or Long) → YT Search Trends → RSS → HN → Curated."""
    ensure_directories()
    discovered: list[dict[str, Any]] = []
    seen_titles: set[str] = set()
    used_titles = _load_local_used_titles()
    if exclude_titles:
        used_titles.extend(t for t in exclude_titles if t and t.strip())

    def _add(items: list[dict[str, Any]], skip_used: bool = True) -> None:
        for item in items:
            raw = item["title"].strip()
            key = raw.lower()
            if not key or key in seen_titles:
                continue
            if skip_used and _is_duplicate_topic(raw, used_titles):
                continue
            seen_titles.add(key)
            discovered.append(item)

    sources = cfg.get("sources", {})

    # 1. YouTube Data API v3: breakout Shorts or Long-form videos (cached for 7 days)
    yt_res_cfg = sources.get("youtube_research", {})
    if use_youtube_research and yt_res_cfg.get("enabled", True):
        try:
            fmt = video_format.lower()
            cache, _refreshed = load_or_refresh_research(cfg)
            _add(list(cache.get(fmt, [])))
            if len(discovered) < limit:
                _add(list(cache.get("search_trends", [])))
        except Exception as exc:
            print(f"[research] YouTube {video_format} research skipped ({exc})")

    # 2. YouTube search autocomplete (free, 0 quota)
    if len(discovered) < limit:
        seeds = list(sources.get("autocomplete_seeds", []))
        if seeds:
            _add(fetch_youtube_autocomplete(seeds, limit_per_seed=3))

    # 3. RSS feeds
    feeds = sources.get("rss_feeds", [])
    headers = {"User-Agent": "DigitalAIAcademyAutomation/1.0"}
    if len(discovered) < limit:
        for feed in feeds:
            try:
                r = requests.get(feed["url"], headers=headers, timeout=7)
                if r.ok:
                    _add(_parse_feed_xml(r.text, feed["name"], limit=10))
            except Exception:
                continue

    # 4. Hacker News
    if len(discovered) < limit:
        try:
            hn_limit = int(sources.get("hacker_news_limit", 15))
            _add(fetch_hacker_news_topics(limit=hn_limit))
        except Exception:
            pass

    # Guarantee we always have useful Tech & AI ideas even offline
    if len(discovered) < limit:
        _add(CURATED_TOPICS)
    # Absolute last resort if everything is exhausted
    if not discovered:
        _add(CURATED_TOPICS, skip_used=False)

    final_topics = discovered[:limit]
    if save_to_queue:
        stamp = now_ist().strftime("%Y%m%d")
        ideas_file = QUEUE_DIR / "ideas" / f"ideas_{stamp}.json"
        ideas_file.write_text(json.dumps(final_topics, indent=2, ensure_ascii=False), encoding="utf-8")

    return final_topics


def generate_content_calendar(
    cfg: dict[str, Any],
    topics: list[dict[str, Any]] | None = None,
    days: int = 7,
) -> Path:
    """Create a weekly publishing schedule mixing Shorts and Long-form videos."""
    ensure_directories()
    if not topics:
        topics = discover_topics(cfg, limit=max(days * 2, 12), save_to_queue=True)

    sched = cfg.get("schedule", {})
    short_time = str(sched.get("short_publish_time_ist", "19:30"))
    long_time = str(sched.get("long_publish_time_ist", "20:30"))
    long_every = max(1, int(sched.get("long_every_n_days", 2)))
    sh, sm = (int(x) for x in short_time.split(":"))
    lh, lm = (int(x) for x in long_time.split(":"))

    today_ist = now_ist().replace(hour=0, minute=0, second=0, microsecond=0)
    entries: list[dict[str, Any]] = []

    for offset in range(days):
        dt_date = (today_ist + timedelta(days=offset + 1)).date()
        weekday = dt_date.strftime("%a")
        short_dt_ist = datetime(dt_date.year, dt_date.month, dt_date.day, sh, sm, tzinfo=IST)
        short_dt_utc = short_dt_ist.astimezone(timezone.utc)
        entries.append({
            "date": dt_date.isoformat(),
            "weekday": weekday,
            "format": "short",
            "publish_at_ist": short_dt_ist.strftime("%Y-%m-%d %H:%M IST"),
            "publish_at_utc": short_dt_utc.isoformat().replace("+00:00", "Z"),
            "topic": topics[offset % len(topics)]["title"],
            "source": topics[offset % len(topics)].get("source", ""),
            "status": "planned",
        })
        if offset % long_every == 0:
            long_dt_ist = datetime(dt_date.year, dt_date.month, dt_date.day, lh, lm, tzinfo=IST)
            long_dt_utc = long_dt_ist.astimezone(timezone.utc)
            long_topic = topics[(offset + 1) % len(topics)]
            entries.append({
                "date": dt_date.isoformat(),
                "weekday": weekday,
                "format": "long",
                "publish_at_ist": long_dt_ist.strftime("%Y-%m-%d %H:%M IST"),
                "publish_at_utc": long_dt_utc.isoformat().replace("+00:00", "Z"),
                "topic": long_topic["title"],
                "source": long_topic.get("source", ""),
                "status": "planned",
            })

    out_path = QUEUE_DIR / "ideas" / f"calendar_{today_ist.strftime('%Y%m%d')}.json"
    out_path.write_text(json.dumps(entries, indent=2, ensure_ascii=False), encoding="utf-8")
    return out_path


def save_script_to_stage(script: dict[str, Any], stage: str = "drafts") -> Path:
    """Persist a script JSON inside queue/<stage>/."""
    ensure_directories()
    slug = slugify(script.get("id") or script.get("title", "video"))
    path = QUEUE_DIR / stage / f"{slug}.json"
    path.write_text(json.dumps(script, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def move_queue_item(item_path: Path, target_stage: str) -> Path:
    """Move a JSON item between queue stages (ideas → drafts → ready → published)."""
    ensure_directories()
    dest = QUEUE_DIR / target_stage / item_path.name
    item_path.replace(dest)
    return dest


def queue_status() -> dict[str, list[str]]:
    """List filenames currently in each queue stage."""
    ensure_directories()
    status: dict[str, list[str]] = {}
    for stage in ("ideas", "drafts", "ready", "published"):
        files = sorted(p.name for p in (QUEUE_DIR / stage).glob("*.json"))
        status[stage] = files
    return status
