"""Multi-backend free Tech & AI script generator (Gemini free tier / Ollama / Offline engine)."""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from typing import Any

import requests

from .config import get_env, slugify


def _extract_json_object(raw: str) -> dict[str, Any]:
    """Extract and parse a JSON object from raw LLM output."""
    text = raw.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if fence:
        text = fence.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]
    return json.loads(text)


def _build_prompt(topic: str, summary: str, video_format: str, scene_count: int, channel_name: str) -> str:
    if video_format == "short":
        length_guide = (
            "40 to 55 seconds total spoken narration (~110-140 words across all scenes). "
            "Open Scene 1 with an irresistible 2-second curiosity hook. "
            "In the final scene, give a crisp value-based subscribe CTA (e.g. 'Subscribe for tomorrow's free AI workflow') "
            "AND a 1-word comment trigger (e.g. 'Comment TOOLS below')."
        )
    else:
        length_guide = (
            f"11 to 13 minutes total spoken narration (STRICTLY 1,800 to 2,200 words total across all {scene_count} scenes; "
            "write 115 to 140 spoken words inside EVERY scene's 'narration' field!). "
            "Explain deeply with concrete tool names, step-by-step workflows, real examples, pros/cons, and mistakes to avoid. "
            "Whenever applicable to the topic, populate: "
            "'diagram' (flow/layers/comparison diagram object), "
            "'code_snippet' (clean 5-10 line Python example), "
            "'key_formula' (plain-text/Unicode equation), and "
            "'math_derivation' (3-5 step plain-text/Unicode derivation list). "
            "Around Scene 7 or 8 (right after delivering a major tip), weave in one natural 1-sentence subscribe reminder "
            "explaining the value viewers get by subscribing to future deep dives. "
            "In the final scene, give a clear subscribe + next-video teaser and a specific question for the comments. "
            "Never rush or write short 1-sentence narrations."
        )

    return f"""You are a senior Tech & AI YouTube scriptwriter for the channel "{channel_name}".
Write an original, high-retention video script in English.
Format: {video_format.upper()} ({length_guide})
Topic: {topic}
Context: {summary}
Number of scenes: {scene_count}

Return ONLY valid JSON with this exact schema:
{{
  "title": "Compelling clickable YouTube title under 70 chars",
  "description": "SEO-friendly YouTube description (2 short paragraphs + key takeaways)",
  "tags": ["8-12 concise tags"],
  "thumbnail_badge": "2 words max e.g. NEW AI",
  "thumbnail_text": "3-5 words punchy headline",
  "cta": "Short value-based subscribe call to action",
  "comment_prompt": "Short engaging first comment question (or 1-word trigger) to spark replies",
  "scenes": [
    {{
      "scene_number": 1,
      "role": "hook|context|point|demo|takeaway|cta",
      "chapter": "Short chapter title",
      "headline": "On-screen headline (3-7 words)",
      "bullets": ["Short card line 1", "Short card line 2"],
      "key_formula": "Optional clean plain-text/Unicode formula or empty string",
      "math_derivation": ["Optional step 1 equation", "Optional step 2 equation"],
      "code_snippet": "Optional 5-10 line Python example using \\n newlines or empty string",
      "diagram": {{"type": "flow|layers|comparison", "title": "Short diagram title", "nodes": ["Step 1", "Step 2", "Step 3", "Step 4"]}},
      "narration": "Natural spoken voiceover text (no markdown, no stage directions)",
      "visual_query": "2-4 word stock video search phrase"
    }}
  ]
}}
"""


def _generate_with_gemini(prompt: str) -> dict[str, Any] | None:
    api_key = get_env("GEMINI_API_KEY")
    if not api_key:
        return None
    model = get_env("GEMINI_MODEL", "gemini-3.5-flash-lite")
    try:
        from google import genai

        client = genai.Client(api_key=api_key)
        last_exc: Exception | None = None
        for attempt in range(1, 4):
            try:
                response = client.models.generate_content(model=model, contents=prompt)
                if response and getattr(response, "text", None):
                    return _extract_json_object(response.text)
            except Exception as exc:
                last_exc = exc
                if attempt < 3 and ("503" in str(exc) or "UNAVAILABLE" in str(exc) or "429" in str(exc)):
                    time.sleep(3 * attempt)
                    continue
                raise
        if last_exc:
            raise last_exc
    except Exception as exc:
        print(f"[script] Gemini unavailable, falling back ({exc})")
    return None


def _generate_with_ollama(prompt: str) -> dict[str, Any] | None:
    host = get_env("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
    model = get_env("OLLAMA_MODEL", "llama3.2")
    try:
        resp = requests.post(
            f"{host}/api/generate",
            json={"model": model, "prompt": prompt, "stream": False, "format": "json"},
            timeout=90,
        )
        if resp.ok:
            data = resp.json()
            return _extract_json_object(data.get("response", ""))
    except Exception:
        pass
    return None


def _generate_offline_template(
    topic: str,
    summary: str,
    video_format: str,
    channel_name: str,
) -> dict[str, Any]:
    """Zero-key, 100% offline structured Tech & AI script engine."""
    context_line = (
        summary.strip()
        if summary and summary.strip()
        else f"{topic} is reshaping how developers, creators, and businesses build software today."
    )
    short_title = topic if len(topic) <= 64 else topic[:61].rstrip() + "..."
    words = [w.strip(".,:;!?()[]") for w in topic.split() if len(w) > 3]
    thumb_words = " ".join(words[:4]).upper() if words else "AI SHIFT 2026"

    if video_format == "short":
        scenes = [
            {
                "scene_number": 1,
                "role": "hook",
                "chapter": "The Shift",
                "headline": "STOP SCROLLING: BIG AI SHIFT",
                "bullets": ["New workflow breakthrough", "Faster & cheaper automation"],
                "narration": f"Here is what most people are missing about {topic}.",
                "visual_query": "futuristic ai neon technology",
            },
            {
                "scene_number": 2,
                "role": "context",
                "chapter": "Why It Matters",
                "headline": "WHY IT MATTERS NOW",
                "bullets": ["Moves beyond basic chat", "Executes real tasks end-to-end"],
                "narration": context_line,
                "visual_query": "artificial intelligence neural network",
            },
            {
                "scene_number": 3,
                "role": "point",
                "chapter": "What Changed",
                "headline": "WHAT ACTUALLY CHANGED",
                "bullets": ["Lower compute cost", "Better open-source tools"],
                "narration": (
                    "Two breakthroughs drove this shift: faster, smaller models that run anywhere, "
                    "and automated pipelines that connect reasoning directly to real software tools."
                ),
                "visual_query": "software developer coding screen",
            },
            {
                "scene_number": 4,
                "role": "takeaway",
                "chapter": "Your Move",
                "headline": "HOW TO STAY AHEAD",
                "bullets": ["Test one workflow weekly", "Build repeatable systems"],
                "narration": (
                    "Do not just watch the headlines. Pick one repetitive task this week, "
                    "automate it with free tools, and measure the time you win back."
                ),
                "visual_query": "futuristic digital workspace dark",
            },
            {
                "scene_number": 5,
                "role": "cta",
                "chapter": "Next Step",
                "headline": "FOLLOW FOR DAILY AI",
                "bullets": ["Free Tech & AI blueprints", "New breakdowns every week"],
                "narration": f"Subscribe to {channel_name} for practical AI breakdowns, and comment what topic we should automate next.",
                "visual_query": "cyberpunk glowing light streaks",
            },
        ]
    else:
        scenes = [
            {
                "scene_number": 1,
                "role": "hook",
                "chapter": "Intro",
                "headline": short_title.upper(),
                "bullets": ["What changed recently", "Real-world impact", "Free tools to try"],
                "narration": (
                    f"In the next few minutes, we are breaking down {topic}. "
                    f"{context_line} And by the end of this video, you will have a clear, practical roadmap "
                    "to actually use this yourself without paying for expensive subscriptions."
                ),
                "visual_query": "futuristic ai technology abstract",
            },
            {
                "scene_number": 2,
                "role": "context",
                "chapter": "The Big Picture",
                "headline": "THE BIG PICTURE",
                "bullets": ["Old approach: manual steps", "New approach: automated loops"],
                "narration": (
                    "For years, tech tools forced you to act as the glue between every app. "
                    "You researched in one window, wrote in another, edited in a third, and published manually. "
                    "Modern AI systems collapse those isolated tools into one connected workflow."
                ),
                "visual_query": "data center server racks blue light",
            },
            {
                "scene_number": 3,
                "role": "point",
                "chapter": "How It Works",
                "headline": "HOW THE STACK WORKS",
                "bullets": ["Input & structured prompts", "Tool calling & validation", "Automated output"],
                "narration": (
                    "Under the hood, reliable automation comes down to three layers: "
                    "clean structured data at the input, clear decision rules or language models in the middle, "
                    "and deterministic verification before anything goes live."
                ),
                "visual_query": "computer circuit board macro neon",
            },
            {
                "scene_number": 4,
                "role": "point",
                "chapter": "Free vs Paid Tools",
                "headline": "FREE STACK ADVANTAGE",
                "bullets": ["Open-source models & FFmpeg", "Zero monthly lock-in", "Full local ownership"],
                "narration": (
                    "You do not need an enterprise budget to start. Free tools like open-source local models, "
                    "neural text-to-speech, Python scripts, and FFmpeg give you complete control over quality, "
                    "speed, and privacy with zero recurring fees."
                ),
                "visual_query": "programmer laptop dark studio",
            },
            {
                "scene_number": 5,
                "role": "demo",
                "chapter": "Practical Workflow",
                "headline": "A 4-STEP PLAYBOOK",
                "bullets": ["1. Capture verified topics", "2. Draft structured scripts", "3. Render & review", "4. Schedule & analyze"],
                "narration": (
                    "Here is the four-step workflow top builders follow. First, pull fresh topics from reliable feeds. "
                    "Second, turn each idea into a structured script with clear chapters. Third, generate assets and "
                    "review the draft privately. Fourth, schedule the upload and feed analytics back into next week's plan."
                ),
                "visual_query": "digital dashboard analytics dark",
            },
            {
                "scene_number": 6,
                "role": "point",
                "chapter": "Common Pitfalls",
                "headline": "MISTAKES TO AVOID",
                "bullets": ["Blindly publishing raw AI text", "Ignoring audience retention", "Static, repetitive visuals"],
                "narration": (
                    "The biggest mistake in AI automation is chasing volume over value. "
                    "Viewers and platforms quickly spot generic, repetitive output. Always keep a human review step, "
                    "tighten the opening hook, and vary your pacing and visuals."
                ),
                "visual_query": "warning glitch screen technology",
            },
            {
                "scene_number": 7,
                "role": "takeaway",
                "chapter": "Key Takeaway",
                "headline": "BUILD ONCE, IMPROVE WEEKLY",
                "bullets": ["Automate the boring 80%", "Invest human effort in taste", "Measure CTR & retention"],
                "narration": (
                    "Think of automation as leverage, not a shortcut. Let scripts handle the repetitive heavy lifting "
                    "so you can spend your energy on sharper topics, better hooks, and real insight for your audience."
                ),
                "visual_query": "modern minimalist tech setup",
            },
            {
                "scene_number": 8,
                "role": "cta",
                "chapter": "Wrap Up",
                "headline": "SUBSCRIBE FOR MORE TECH & AI",
                "bullets": ["Free open-source pipelines", "Weekly AI deep dives"],
                "narration": (
                    f"If this breakdown helped, subscribe to {channel_name} for more practical Tech and AI guides. "
                    "Drop a comment telling me which part of your workflow you want to automate next, and I will see you in the next video."
                ),
                "visual_query": "abstract glowing waves dark background",
            },
        ]

    description = (
        f"{topic}\n\n"
        f"{context_line}\n\n"
        f"In this {video_format} breakdown from {channel_name}, we cover why this matters, "
        "how the technology works under the hood, and the practical free tools you can use right away.\n\n"
        "Disclosure: Parts of this production use AI-assisted scripting, voice synthesis, and automation."
    )

    return {
        "title": short_title,
        "description": description,
        "tags": ["AI", "Artificial Intelligence", "Tech News", "Automation", "Open Source", "Tech Explained", "Future Tech", "Programming"],
        "thumbnail_badge": "AI EXPLAINED" if video_format == "long" else "AI SHORT",
        "thumbnail_text": thumb_words,
        "cta": f"Subscribe to {channel_name} for more Tech & AI workflows.",
        "scenes": scenes,
    }


def _count_narration_words(data: dict[str, Any]) -> int:
    scenes = data.get("scenes") or []
    return sum(len(str(s.get("narration") or "").split()) for s in scenes)


def _expand_long_script_if_short(
    data: dict[str, Any],
    topic: str,
    channel_name: str,
    min_words: int = 1680,
) -> dict[str, Any]:
    """Expand long-form scenes in batches so total narration reliably exceeds 10 minutes."""
    current_words = _count_narration_words(data)
    if current_words >= min_words or not get_env("GEMINI_API_KEY"):
        return data

    scenes = list(data.get("scenes") or [])
    if not scenes:
        return data

    # Expand in batches of 8 scenes so Gemini never truncates long JSON output
    target_per_scene = max(115, int(min_words / max(len(scenes), 1)) + 12)
    updated_scenes: list[dict[str, Any]] = []
    batch_size = 8
    for start in range(0, len(scenes), batch_size):
        chunk = scenes[start : start + batch_size]
        expand_prompt = (
            f"You are expanding a section of a 12-minute YouTube tutorial for '{channel_name}' on: {topic}.\n"
            f"Expand ONLY the 'narration' field of each scene below to {target_per_scene}-{target_per_scene + 25} rich, "
            "clear, natural spoken English words (concrete examples, step-by-step explanations, intuition, pros/cons, and pitfalls). "
            "Keep all other fields (headline, bullets, key_formula, math_derivation, code_snippet, diagram, chapter, role) intact. "
            "Return ONLY valid JSON: {\"scenes\": [...]}\n\n"
            f"{json.dumps({'scenes': chunk}, ensure_ascii=False)}"
        )
        res = _generate_with_gemini(expand_prompt)
        new_chunk = (res or {}).get("scenes") if isinstance(res, dict) else None
        if isinstance(new_chunk, list) and len(new_chunk) == len(chunk):
            updated_scenes.extend(new_chunk)
        else:
            updated_scenes.extend(chunk)

    candidate = dict(data)
    candidate["scenes"] = updated_scenes
    if _count_narration_words(candidate) > current_words:
        return candidate
    return data


def generate_script(
    topic: str,
    cfg: dict[str, Any],
    video_format: str = "short",
    summary: str = "",
    backend: str = "auto",
) -> dict[str, Any]:
    """Generate a structured YouTube script JSON using the chosen free backend."""
    video_format = video_format.lower()
    if video_format not in ("short", "long"):
        raise ValueError("video_format must be 'short' or 'long'")

    channel = cfg.get("channel", {})
    fmt_cfg = cfg["formats"][video_format]
    channel_name = channel.get("name", "DigitalAIAcademy")
    scene_count = int(fmt_cfg.get("scene_count", 5 if video_format == "short" else 8))
    prompt = _build_prompt(topic, summary, video_format, scene_count, channel_name)

    data: dict[str, Any] | None = None
    used_backend = "template"

    if backend in ("auto", "gemini"):
        data = _generate_with_gemini(prompt)
        if data:
            used_backend = "gemini"
            if video_format == "long":
                min_sec = int(fmt_cfg.get("min_duration_sec", 630))
                # ~2.65 words/sec at edge-tts +6% rate -> require enough words to clear 10+ minutes safely
                min_words = max(1680, int(min_sec * 2.65))
                data = _expand_long_script_if_short(data, topic, channel_name, min_words=min_words)

    if data is None and backend in ("auto", "ollama"):
        data = _generate_with_ollama(prompt)
        if data:
            used_backend = "ollama"

    if data is None:
        data = _generate_offline_template(topic, summary, video_format, channel_name)
        used_backend = "template"

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    script_id = f"{video_format}_{slugify(topic, 34)}_{stamp}"

    suffix = fmt_cfg.get("title_suffix", "")
    title = str(data.get("title") or topic).strip()
    if suffix and suffix.strip() not in title and len(title) + len(suffix) <= 100:
        title = title + suffix

    default_tags = list(channel.get("default_tags", []))
    tags = list(dict.fromkeys([t.strip() for t in (data.get("tags") or []) + default_tags if t and t.strip()]))[:15]

    sub_url = str(channel.get("subscribe_url") or "").strip()
    description = str(data.get("description", topic)).strip()
    if sub_url and sub_url not in description:
        description = (
            f"{description}\n\n"
            f"Subscribe to {channel_name} for daily free AI tools & tutorials:\n{sub_url}"
        )
    comment_prompt = str(data.get("comment_prompt") or "").strip() or (
        f"Which AI tool or tip from this video will you try first? Comment below — and subscribe to {channel_name} for tomorrow's breakdown!"
    )

    return {
        "id": script_id,
        "format": video_format,
        "topic": topic,
        "backend": used_backend,
        "created_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "title": title,
        "description": description,
        "tags": tags,
        "thumbnail_badge": str(data.get("thumbnail_badge", "TECH & AI")).strip()[:18],
        "thumbnail_text": str(data.get("thumbnail_text", topic[:28])).strip(),
        "cta": str(data.get("cta", "")).strip(),
        "comment_prompt": comment_prompt,
        "subscribe_url": sub_url,
        "category_id": str(channel.get("category_id", "28")),
        "made_for_kids": bool(channel.get("made_for_kids", False)),
        "contains_synthetic_media": bool(channel.get("contains_synthetic_media", True)),
        "scenes": data.get("scenes", []),
    }
