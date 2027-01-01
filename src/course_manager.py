"""12-Week Machine Learning Study Tutorial Course manager & script generator."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import IST, ROOT_DIR, now_ist, slugify
from .script_generator import _expand_long_script_if_short, _generate_with_gemini, _generate_with_ollama

CURRICULUM_DIR = ROOT_DIR / "curriculum"
COURSE_PATH = CURRICULUM_DIR / "ml_course.json"
STATE_PATH = CURRICULUM_DIR / "course_state.json"

LONG_PLAYLIST_TITLE = "Machine Learning Full Course (12 Weeks) | DigitalAIAcademy"
SHORT_PLAYLIST_TITLE = "ML in 60 Seconds — 12-Week Revision Shorts | DigitalAIAcademy"


def load_course() -> dict[str, Any]:
    """Load the 12-module, 130-lesson ML course curriculum."""
    return json.loads(COURSE_PATH.read_text(encoding="utf-8"))


def load_state() -> dict[str, Any]:
    """Load published/built course progress state."""
    if not STATE_PATH.exists():
        return {"playlists": {}, "long": {}, "short": {}}
    data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    data.setdefault("playlists", {})
    data.setdefault("long", {})
    data.setdefault("short", {})
    return data


def save_state(state: dict[str, Any]) -> None:
    """Persist course progress state cleanly."""
    CURRICULUM_DIR.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def get_lesson(lesson_number: int) -> dict[str, Any]:
    """Return a single lesson dict by 1-indexed lesson_number."""
    course = load_course()
    for lesson in course["lessons"]:
        if int(lesson["lesson_number"]) == int(lesson_number):
            return lesson
    raise ValueError(f"Lesson #{lesson_number} not found (valid range: 1-{course['total_lessons']}).")


def _extract_uploaded_lesson_numbers(remote_titles: list[str] | None, video_format: str) -> set[int]:
    """Parse already-uploaded lesson numbers from YouTube titles so cloud runners never duplicate."""
    found: set[int] = set()
    if not remote_titles:
        return found
    pattern = r"ML\s+Course\s+#(\d+)" if video_format == "long" else r"ML\s+in\s+60s\s+#(\d+)"
    for title in remote_titles:
        m = re.search(pattern, title, flags=re.IGNORECASE)
        if m:
            found.add(int(m.group(1)))
    return found


def get_next_lesson(
    video_format: str = "long",
    module_number: int | None = None,
    remote_titles: list[str] | None = None,
) -> dict[str, Any] | None:
    """Find the next unpublished lesson in order (checking both local state and YouTube titles)."""
    fmt = video_format.lower()
    course = load_course()
    state = load_state()
    done_local = {
        int(k)
        for k, v in state.get(fmt, {}).items()
        if isinstance(v, dict) and v.get("status") == "published"
    }
    done_remote = _extract_uploaded_lesson_numbers(remote_titles, fmt)
    done = done_local | done_remote

    for lesson in course["lessons"]:
        if module_number is not None and int(lesson["module_number"]) != int(module_number):
            continue
        if int(lesson["lesson_number"]) not in done:
            return lesson
    return None


def mark_lesson_published(
    lesson_number: int,
    video_format: str,
    video_id: str,
    url: str,
    title: str,
    playlist_id: str | None = None,
) -> None:
    """Record a lesson as published on YouTube."""
    fmt = video_format.lower()
    state = load_state()
    if playlist_id:
        state["playlists"][fmt] = playlist_id
    state[fmt][str(lesson_number)] = {
        "status": "published",
        "video_id": video_id,
        "url": url,
        "title": title,
        "published_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "published_at_ist": now_ist().strftime("%Y-%m-%d %H:%M:%S IST"),
    }
    save_state(state)


def mark_lesson_built(lesson_number: int, video_format: str, output_dir: str) -> None:
    """Record a lesson as built locally (without overwriting a published record)."""
    fmt = video_format.lower()
    state = load_state()
    existing = state[fmt].get(str(lesson_number), {})
    if existing.get("status") == "published":
        return
    state[fmt][str(lesson_number)] = {
        "status": "built",
        "output_dir": output_dir,
        "built_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "built_at_ist": now_ist().strftime("%Y-%m-%d %H:%M:%S IST"),
    }
    save_state(state)


def course_progress_summary(module_filter: int | None = None) -> dict[str, Any]:
    """Summarize progress across all 12 modules for both Long tutorials and Short flashcards."""
    course = load_course()
    state = load_state()
    long_pub = {int(k) for k, v in state["long"].items() if v.get("status") == "published"}
    short_pub = {int(k) for k, v in state["short"].items() if v.get("status") == "published"}

    rows: list[dict[str, Any]] = []
    for mod in course["modules"]:
        mnum = int(mod["module_number"])
        if module_filter is not None and mnum != int(module_filter):
            continue
        mod_lessons = [l for l in course["lessons"] if int(l["module_number"]) == mnum]
        l_done = sum(1 for l in mod_lessons if int(l["lesson_number"]) in long_pub)
        s_done = sum(1 for l in mod_lessons if int(l["lesson_number"]) in short_pub)
        rows.append({
            "module_number": mnum,
            "week": mod["week"],
            "title": mod["title"],
            "total": len(mod_lessons),
            "long_done": l_done,
            "short_done": s_done,
        })

    return {
        "course_title": course["course_title"],
        "total_lessons": course["total_lessons"],
        "long_published": len(long_pub),
        "short_published": len(short_pub),
        "modules": rows,
        "next_long": get_next_lesson("long", module_filter),
        "next_short": get_next_lesson("short", module_filter),
    }


def _build_tutorial_prompt(
    lesson: dict[str, Any],
    next_lesson: dict[str, Any] | None,
    video_format: str,
    scene_count: int,
    channel_name: str,
) -> str:
    objs = "; ".join(lesson.get("learning_objectives", []))
    is_project = lesson.get("kind") == "project"
    tech_line = f"ML Techniques: {lesson['ml_techniques']}\n" if lesson.get("ml_techniques") else ""
    section_line = f"Sub-section: {lesson['section']}\n" if lesson.get("section") and not is_project else ""
    code_guide = (
        "Include 1 to 2 scenes with a crisp, real 4-7 line Python snippet in \"code_snippet\" (using numpy/pandas/sklearn/pytorch/tensorflow as appropriate)."
        if lesson.get("has_code")
        else "Leave \"code_snippet\" empty unless a 2-3 line illustrative example genuinely helps."
    )
    math_guide = (
        "Include a clean, ASCII/Unicode formula in \"key_formula\" (no LaTeX backslashes, e.g. \"MAE = (1/n) * sum(|y - y_hat|)\" or \"y = w*x + b\") on key concept scenes."
        if lesson.get("has_math")
        else "Leave \"key_formula\" empty unless a simple equation genuinely helps."
    )
    next_teaser = (
        f"Next lesson: {next_lesson['topic']} (Module {next_lesson['module_number']}, {next_lesson['week']})."
        if next_lesson
        else "This is the final capstone lesson of the 12-week Machine Learning course!"
    )

    if video_format == "short":
        length_guide = (
            "45 to 55 seconds total spoken narration (~115-140 words across all scenes). "
            "Make it a punchy 60-second revision flashcard for students."
        )
        structure_guide = "Scene 1: Hook question, Scene 2: Clear definition, Scene 3: Core rule/formula/code, Scene 4: Real example, Scene 5: Quick takeaway + next lesson CTA."
    else:
        length_guide = (
            f"11 to 13 minutes total spoken narration (STRICTLY 1,800 to 2,200 words total across all {scene_count} scenes; "
            "write 115 to 140 spoken words in EVERY scene's narration!). "
            "Teach step-by-step like a clear, engaging computer science instructor with concrete examples, intuition, "
            "diagrams, Python code snippets, and step-by-step mathematical derivations whenever applicable."
        )
        if is_project:
            structure_guide = (
                "Scene 1: Project goal & why it matters, Scene 2: Dataset & problem framing, "
                "Scene 3: Data preprocessing & features, Scene 4: Model architecture/algorithm, "
                "Scene 5: Training Python code walkthrough, Scene 6: Evaluation metrics & results interpretation, "
                "Scene 7: Common mistakes & improvements, Scene 8: Recap & next project CTA."
            )
        else:
            structure_guide = (
                "Scene 1: Hook & learning objectives, Scene 2: Simple definition, "
                "Scene 3: Real-life analogy & intuition, Scene 4: Core mechanics / math, "
                "Scene 5: Practical Python example, Scene 6: Real-world ML use case, "
                "Scene 7: Common mistakes & interview tip, Scene 8: Quick recap & next lesson teaser."
            )

    return f"""You are a clear, expert Machine Learning educator teaching on the YouTube channel "{channel_name}".
Write an accurate, beginner-friendly study tutorial script in English.

Course: Machine Learning Full Course (12 Weeks)
Lesson #{lesson['lesson_number']}: {lesson['topic']}
Module {lesson['module_number']} ({lesson['week']}): {lesson['module_title']}
Type: {"Hands-on Practical Project" if is_project else "Concept Tutorial"}
{section_line}{tech_line}Key Learning Objectives: {objs}
{next_teaser}

Format: {video_format.upper()} ({length_guide})
Structure: {structure_guide}
Code Guidance: {code_guide}
Math Guidance: {math_guide}

Return ONLY valid JSON with this exact schema:
{{
  "title": "Short clear SEO title for the topic (do NOT add episode prefix; system adds it)",
  "description": "Structured YouTube description summarizing what students learn in this lesson",
  "tags": ["10-12 relevant ML/AI tutorial tags"],
  "thumbnail_badge": "2 words max e.g. WEEK {lesson['module_number']} ML",
  "thumbnail_text": "3-5 words punchy study headline",
  "cta": "Short subscribe + comment practice question CTA",
  "scenes": [
    {{
      "scene_number": 1,
      "role": "hook|definition|intuition|math|code|example|mistakes|recap|cta",
      "chapter": "Short chapter title",
      "headline": "On-screen headline (3-7 words)",
      "bullets": ["Concise study note 1", "Concise study note 2", "Concise study note 3"],
      "key_formula": "Optional clean plain-text equation or empty string",
      "math_derivation": ["Optional step 1 equation", "Optional step 2 equation", "Optional step 3 equation"],
      "code_snippet": "Optional 4-9 line Python snippet using \\n newlines or empty string",
      "diagram": {{"type": "flow|layers|comparison", "title": "Short diagram title", "nodes": ["Step 1", "Step 2", "Step 3", "Step 4"]}},
      "narration": "Natural spoken teacher voiceover (no markdown, no stage directions, spell out symbols smoothly)",
      "visual_query": "2-4 word tech education phrase"
    }}
  ]
}}
"""


def _offline_tutorial_template(
    lesson: dict[str, Any],
    next_lesson: dict[str, Any] | None,
    video_format: str,
    channel_name: str,
) -> dict[str, Any]:
    """Structured offline study-tutorial script tailored to the exact ML lesson."""
    topic = lesson["topic"]
    mod_num = lesson["module_number"]
    week = lesson["week"]
    mod_title = lesson["module_title"]
    objs = lesson.get("learning_objectives") or [f"Understand {topic}", f"Apply {topic} in real ML projects"]
    tech = lesson.get("ml_techniques") or ""
    next_text = (
        f"Next up is Lesson {next_lesson['lesson_number']}: {next_lesson['topic']}."
        if next_lesson
        else "Congratulations on completing all 12 weeks of the Machine Learning course!"
    )

    sample_code = ""
    if lesson.get("has_code"):
        sample_code = (
            f"# {topic} starter template\n"
            "from sklearn.model_selection import train_test_split\n"
            "from sklearn.preprocessing import StandardScaler\n\n"
            "X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2)\n"
            "# Fit scaler & model strictly on training data"
        )

    if video_format == "short":
        scenes = [
            {
                "scene_number": 1,
                "role": "hook",
                "chapter": "Quick Hook",
                "headline": topic.upper()[:42],
                "bullets": [f"Module {mod_num} • {week}", objs[0]],
                "key_formula": "",
                "code_snippet": "",
                "narration": f"Welcome to {channel_name} rapid ML revision. In sixty seconds, let us master {topic} from {week}.",
                "visual_query": "machine learning concept dark",
            },
            {
                "scene_number": 2,
                "role": "definition",
                "chapter": "Core Concept",
                "headline": "WHAT IT IS",
                "bullets": objs[:3],
                "key_formula": "",
                "code_snippet": "",
                "narration": f"{topic} is a core topic inside {mod_title}. The key idea is: {objs[0]}.",
                "visual_query": "data science study abstract",
            },
            {
                "scene_number": 3,
                "role": "intuition",
                "chapter": "Key Rule",
                "headline": "REMEMBER THIS RULE",
                "bullets": [objs[1] if len(objs) > 1 else "Focus on clean data and clear metrics", tech or "Practice on a small dataset"],
                "key_formula": "",
                "code_snippet": sample_code if lesson.get("has_code") else "",
                "narration": f"Here is the rule to remember for exams and interviews: {objs[1] if len(objs) > 1 else objs[0]}.",
                "visual_query": "python code dark screen",
            },
            {
                "scene_number": 4,
                "role": "example",
                "chapter": "Real World",
                "headline": "WHERE IT IS USED",
                "bullets": [objs[-1], "Always validate on unseen test data"],
                "key_formula": "",
                "code_snippet": "",
                "narration": f"In real ML workflows, engineers apply {topic} to build reliable systems. Key takeaway: {objs[-1]}.",
                "visual_query": "artificial intelligence analytics",
            },
            {
                "scene_number": 5,
                "role": "cta",
                "chapter": "Next Lesson",
                "headline": "SAVE & CONTINUE",
                "bullets": [f"Subscribe to {channel_name}", "Full 12-week playlist on channel"],
                "key_formula": "",
                "code_snippet": "",
                "narration": f"Save this Short for revision and subscribe to {channel_name}. {next_text}",
                "visual_query": "futuristic education neon",
            },
        ]
    else:
        scenes = [
            {
                "scene_number": 1,
                "role": "hook",
                "chapter": "Lesson Overview",
                "headline": topic.upper()[:46],
                "bullets": [f"Lesson #{lesson['lesson_number']} • Module {mod_num} ({week})", mod_title, f"Technique: {tech}" if tech else "Beginner-friendly breakdown"],
                "key_formula": "",
                "code_snippet": "",
                "narration": f"Welcome back to {channel_name}. In Lesson {lesson['lesson_number']} of our 12-week Machine Learning course, we are studying {topic} inside {mod_title}.",
                "visual_query": "machine learning study neon",
            },
            {
                "scene_number": 2,
                "role": "definition",
                "chapter": "Learning Goals",
                "headline": "WHAT YOU WILL LEARN",
                "bullets": objs[:3],
                "key_formula": "",
                "code_snippet": "",
                "narration": f"By the end of this tutorial, you will be able to {'; '.join(o.lower() for o in objs[:3])}.",
                "visual_query": "data science education",
            },
            {
                "scene_number": 3,
                "role": "intuition",
                "chapter": "Core Intuition",
                "headline": "SIMPLE INTUITION",
                "bullets": [objs[0], "Think input → pattern → prediction", "Start simple before scaling up"],
                "key_formula": "",
                "code_snippet": "",
                "narration": f"Let us start with the intuition behind {topic}. {objs[0]}. Always understand why an approach works before memorizing syntax.",
                "visual_query": "neural network intuition",
            },
            {
                "scene_number": 4,
                "role": "math",
                "chapter": "How It Works",
                "headline": "CORE MECHANICS",
                "bullets": objs[:3],
                "key_formula": "Prediction = Model(Features, Learned Parameters)" if lesson.get("has_math") else "",
                "code_snippet": "",
                "narration": f"Under the hood, {topic} relies on disciplined steps. {objs[1] if len(objs) > 1 else objs[0]}. Keeping data clean and evaluating honestly makes all the difference.",
                "visual_query": "mathematics equations dark",
            },
            {
                "scene_number": 5,
                "role": "code",
                "chapter": "Python Walkthrough",
                "headline": "HANDS-ON PYTHON PATTERN",
                "bullets": ["Split train/test before preprocessing", "Keep code inside reusable pipelines", "Log metrics for fair comparison"],
                "key_formula": "",
                "code_snippet": sample_code,
                "narration": f"In Python, always structure your {topic} workflow cleanly: split your data first, fit transformations strictly on the training set, and evaluate on unseen test data.",
                "visual_query": "python programming laptop",
            },
            {
                "scene_number": 6,
                "role": "example",
                "chapter": "Real Application",
                "headline": "REAL-WORLD APPLICATION",
                "bullets": [objs[-1], "Validate business impact, not just score", "Monitor performance after deployment"],
                "key_formula": "",
                "code_snippet": "",
                "narration": f"In industry, {topic} shows up across real products. Remember: {objs[-1]}. Great ML engineers tie every metric back to a real user decision.",
                "visual_query": "technology analytics dashboard",
            },
            {
                "scene_number": 7,
                "role": "mistakes",
                "chapter": "Exam & Interview Tips",
                "headline": "COMMON MISTAKES TO AVOID",
                "bullets": ["Skipping baseline comparisons", "Data leakage across splits", "Ignoring edge cases and bias"],
                "key_formula": "",
                "code_snippet": "",
                "narration": "Here are three pitfalls to avoid in exams and interviews: skipping a simple baseline, leaking test information during preprocessing, and forgetting to check failure cases.",
                "visual_query": "coding review checklist",
            },
            {
                "scene_number": 8,
                "role": "recap",
                "chapter": "Recap & Next Lesson",
                "headline": "KEY TAKEAWAYS",
                "bullets": objs[:2] + [next_text],
                "key_formula": "",
                "code_snippet": "",
                "narration": f"Great job completing Lesson {lesson['lesson_number']} on {topic}. Subscribe to {channel_name} and save the 12-week playlist so you never miss a lesson. {next_text}",
                "visual_query": "futuristic ai education",
            },
        ]

    return {
        "title": topic,
        "description": f"Complete beginner-friendly tutorial on {topic} ({mod_title}, {week}).",
        "tags": ["Machine Learning", "ML Course", "AI Tutorial", "Data Science", mod_title, week],
        "thumbnail_badge": f"WEEK {mod_num} ML",
        "thumbnail_text": " ".join(topic.split()[:4]).upper(),
        "cta": f"Subscribe to {channel_name} for the full 12-week Machine Learning course!",
        "scenes": scenes,
    }


def generate_course_script(
    lesson: dict[str, Any],
    cfg: dict[str, Any],
    video_format: str = "long",
    backend: str = "auto",
) -> dict[str, Any]:
    """Generate a structured ML study-tutorial script for a curriculum lesson."""
    fmt = video_format.lower()
    if fmt not in ("short", "long"):
        raise ValueError("video_format must be 'short' or 'long'")

    course = load_course()
    total = int(course["total_lessons"])
    num = int(lesson["lesson_number"])
    next_lesson = None
    if num < total:
        next_lesson = get_lesson(num + 1)

    channel = cfg.get("channel", {})
    fmt_cfg = cfg["formats"][fmt]
    channel_name = channel.get("name", "DigitalAIAcademy")
    scene_count = int(fmt_cfg.get("scene_count", 5 if fmt == "short" else 8))

    prompt = _build_tutorial_prompt(lesson, next_lesson, fmt, scene_count, channel_name)
    data: dict[str, Any] | None = None
    used_backend = "template"

    if backend in ("auto", "gemini"):
        data = _generate_with_gemini(prompt)
        if data:
            used_backend = "gemini"
            if fmt == "long":
                min_sec = int(fmt_cfg.get("min_duration_sec", 630))
                min_words = max(1680, int(min_sec * 2.65))
                data = _expand_long_script_if_short(data, lesson["topic"], channel_name, min_words=min_words)

    if data is None and backend in ("auto", "ollama"):
        data = _generate_with_ollama(prompt)
        if data:
            used_backend = "ollama"

    if data is None:
        data = _offline_tutorial_template(lesson, next_lesson, fmt, channel_name)
        used_backend = "template"

    # Build clean numbered SEO title within YouTube's 100-char cap
    raw_topic = lesson["topic"].strip()
    mod_num = lesson["module_number"]
    week = lesson["week"]
    if fmt == "short":
        prefix = f"ML in 60s #{num:02d} | "
        suffix = " #Shorts #MachineLearning #AI"
        max_body = 100 - len(prefix) - len(suffix)
        body = raw_topic if len(raw_topic) <= max_body else raw_topic[: max_body - 3].rstrip() + "..."
        title = f"{prefix}{body}{suffix}"
    else:
        prefix = f"ML Course #{num:02d} | "
        suffix = f" (Module {mod_num}, {week})"
        max_body = 100 - len(prefix) - len(suffix)
        body = raw_topic if len(raw_topic) <= max_body else raw_topic[: max_body - 3].rstrip() + "..."
        title = f"{prefix}{body}{suffix}"

    obj_lines = "\n".join(f"• {o}" for o in lesson.get("learning_objectives", []))
    tech_block = f"\nML Techniques: {lesson['ml_techniques']}\n" if lesson.get("ml_techniques") else ""
    next_block = (
        f"\nNext Lesson: #{next_lesson['lesson_number']:02d} — {next_lesson['topic']} (Module {next_lesson['module_number']}, {next_lesson['week']})"
        if next_lesson
        else "\n🎉 Final lesson of the 12-week Machine Learning Full Course!"
    )
    description = (
        f"Machine Learning Full Course (12 Weeks) — {channel_name}\n"
        f"Lesson #{num:02d} | Module {mod_num} ({week}): {lesson['module_title']}\n"
        f"Topic: {raw_topic}{tech_block}\n\n"
        f"{str(data.get('description', '')).strip()}\n\n"
        f"What You'll Learn:\n{obj_lines}\n"
        f"{next_block}\n\n"
        "Disclosure: This educational video uses AI-assisted scripting, neural voiceover, and automated slide rendering."
    ).strip()

    default_tags = [
        "Machine Learning",
        "ML Course",
        "Deep Learning",
        "Data Science",
        "Python",
        "Artificial Intelligence",
        channel_name,
        lesson["module_title"],
        week,
    ] + list(channel.get("default_tags", []))
    tags = list(dict.fromkeys([t.strip() for t in (data.get("tags") or []) + default_tags if t and t.strip()]))[:15]

    badge_default = f"PROJECT {lesson['module_lesson_index']}" if lesson.get("kind") == "project" else f"WEEK {mod_num} ML"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    script_id = f"ml_{fmt}_{num:03d}_{slugify(raw_topic, 26)}_{stamp}"

    return {
        "id": script_id,
        "format": fmt,
        "is_course_lesson": True,
        "lesson_number": num,
        "module_number": mod_num,
        "week": week,
        "module_title": lesson["module_title"],
        "kind": lesson.get("kind", "lesson"),
        "topic": raw_topic,
        "backend": used_backend,
        "created_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "created_at_ist": now_ist().strftime("%Y-%m-%d %H:%M:%S IST"),
        "title": title,
        "description": description,
        "tags": tags,
        "thumbnail_badge": str(data.get("thumbnail_badge") or badge_default).strip()[:18],
        "thumbnail_text": str(data.get("thumbnail_text") or " ".join(raw_topic.split()[:4])).strip(),
        "cta": str(data.get("cta", "")).strip(),
        "category_id": str(channel.get("category_id", "28")),
        "made_for_kids": bool(channel.get("made_for_kids", False)),
        "contains_synthetic_media": bool(channel.get("contains_synthetic_media", True)),
        "scenes": data.get("scenes", []),
    }
