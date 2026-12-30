"""Free voiceover synthesis (edge-tts + offline Windows SAPI fallback) and SRT/ASS captions."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any


def probe_duration(media_path: Path) -> float:
    """Get exact media duration in seconds using ffprobe."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "json",
        str(media_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    data = json.loads(res.stdout)
    return float(data["format"]["duration"])


async def _edge_tts_synthesize(
    text: str,
    audio_path: Path,
    voice: str,
    rate: str,
    pitch: str,
    volume: str,
) -> list[dict[str, Any]]:
    import edge_tts

    communicate = edge_tts.Communicate(
        text=text,
        voice=voice,
        rate=rate,
        pitch=pitch,
        volume=volume,
        boundary="WordBoundary",
    )
    words: list[dict[str, Any]] = []
    with audio_path.open("wb") as audio_file:
        async for chunk in communicate.stream():
            ctype = chunk.get("type")
            if ctype == "audio":
                audio_file.write(chunk["data"])
            elif ctype == "WordBoundary":
                start = chunk["offset"] / 10_000_000.0
                dur = chunk["duration"] / 10_000_000.0
                words.append({
                    "text": chunk["text"],
                    "start": start,
                    "end": start + max(dur, 0.08),
                })
    return words


def _sapi_synthesize(text: str, wav_path: Path, rate: int = 1) -> None:
    """Offline Windows SAPI synthesis via pywin32."""
    import win32com.client

    speaker = win32com.client.Dispatch("SAPI.SpVoice")
    speaker.Rate = max(-10, min(10, int(rate)))
    stream = win32com.client.Dispatch("SAPI.SpFileStream")
    # 3 = SSFMCreateForWrite
    stream.Open(str(wav_path), 3)
    speaker.AudioOutputStream = stream
    speaker.Speak(text)
    stream.Close()


def _estimate_word_timings(text: str, total_duration: float) -> list[dict[str, Any]]:
    """Create proportional word timings weighted by word length & punctuation pauses."""
    raw_words = [w for w in text.split() if w.strip()]
    if not raw_words:
        return []
    weights: list[float] = []
    for w in raw_words:
        weight = max(1.5, float(len(w.strip(".,!?;:"))))
        if w.endswith((".", "!", "?")):
            weight += 3.5
        elif w.endswith((",", ";", ":")):
            weight += 1.6
        weights.append(weight)
    total_weight = sum(weights)
    usable = max(total_duration - 0.12, 0.4)
    cursor = 0.05
    timings: list[dict[str, Any]] = []
    for word, weight in zip(raw_words, weights):
        dur = usable * (weight / total_weight)
        timings.append({"text": word, "start": cursor, "end": cursor + dur})
        cursor += dur
    return timings


def _convert_to_mp3(src_wav: Path, dst_mp3: Path) -> None:
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(src_wav),
            "-codec:a",
            "libmp3lame",
            "-b:a",
            "192k",
            "-ar",
            "44100",
            str(dst_mp3),
        ],
        capture_output=True,
        check=True,
    )


def synthesize_scene_audio(
    text: str,
    output_audio: Path,
    cfg: dict[str, Any],
) -> tuple[float, list[dict[str, Any]], str]:
    """Synthesize narration audio and return (duration_sec, word_timings, engine_used)."""
    tts_cfg = cfg.get("tts", {})
    voice = tts_cfg.get("voice", "en-US-GuyNeural")
    rate = tts_cfg.get("rate", "+6%")
    pitch = tts_cfg.get("pitch", "+0Hz")
    volume = tts_cfg.get("volume", "+0%")
    allow_fallback = bool(tts_cfg.get("allow_offline_fallback", True))

    output_audio.parent.mkdir(parents=True, exist_ok=True)

    # 1. Primary: free Microsoft Edge neural TTS with word-level timestamps + backup voice
    voice_candidates = [voice]
    for alt_voice in ("en-US-GuyNeural", "en-US-AriaNeural"):
        if alt_voice not in voice_candidates:
            voice_candidates.append(alt_voice)

    last_edge_exc: Exception | None = None
    for candidate_voice in voice_candidates:
        for attempt in range(1, 3):
            try:
                words = asyncio.run(_edge_tts_synthesize(text, output_audio, candidate_voice, rate, pitch, volume))
                if output_audio.exists() and output_audio.stat().st_size > 200:
                    duration = probe_duration(output_audio)
                    if not words:
                        words = _estimate_word_timings(text, duration)
                    return duration, words, "edge-tts"
            except Exception as exc:
                last_edge_exc = exc
                output_audio.unlink(missing_ok=True)
                if attempt < 2:
                    time.sleep(1.0)
    if last_edge_exc is not None:
        if not allow_fallback:
            raise RuntimeError(f"edge-tts failed and offline fallback is disabled: {last_edge_exc}") from last_edge_exc
        print(f"[tts] edge-tts unavailable after retries ({last_edge_exc}); falling back to offline TTS.")

    # 2. Offline fallback: Windows SAPI
    tmp_wav = output_audio.with_suffix(".sapi.wav")
    try:
        _sapi_synthesize(text, tmp_wav, rate=int(tts_cfg.get("offline_rate", 1)))
        _convert_to_mp3(tmp_wav, output_audio)
        tmp_wav.unlink(missing_ok=True)
        duration = probe_duration(output_audio)
        words = _estimate_word_timings(text, duration)
        return duration, words, "windows-sapi"
    except Exception as exc:
        tmp_wav.unlink(missing_ok=True)
        # 3. Last-resort silent audio track so pipeline never hard-crashes in headless CI
        est_dur = max(3.5, len(text.split()) / 2.6)
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=44100:cl=stereo",
                "-t",
                f"{est_dur:.2f}",
                "-c:a",
                "libmp3lame",
                str(output_audio),
            ],
            capture_output=True,
            check=True,
        )
        words = _estimate_word_timings(text, est_dur)
        print(f"[tts] Warning: voice synthesis unavailable ({exc}); generated silent timing track.")
        return est_dur, words, "silent-fallback"


def _fmt_srt_time(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    h, rem = divmod(ms_total, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _fmt_ass_time(seconds: float) -> str:
    cs_total = max(0, int(round(seconds * 100)))
    h, rem = divmod(cs_total, 360_000)
    m, rem = divmod(rem, 6000)
    s, cs = divmod(rem, 100)
    return f"{h:d}:{m:02d}:{s:02d}.{cs:02d}"


def _chunk_words(words: list[dict[str, Any]], chunk_size: int) -> list[list[dict[str, Any]]]:
    chunks: list[list[dict[str, Any]]] = []
    cur: list[dict[str, Any]] = []
    for w in words:
        cur.append(w)
        ends_sentence = w["text"].endswith((".", "!", "?", ";", ":"))
        if len(cur) >= chunk_size or (ends_sentence and len(cur) >= max(2, chunk_size // 2)):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    return chunks


def _escape_ass(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def write_srt(words: list[dict[str, Any]], out_path: Path, words_per_chunk: int = 6) -> Path:
    """Write standard SRT subtitle file for YouTube CC upload."""
    chunks = _chunk_words(words, words_per_chunk)
    lines: list[str] = []
    for idx, chunk in enumerate(chunks, start=1):
        start = _fmt_srt_time(chunk[0]["start"])
        end = _fmt_srt_time(max(chunk[-1]["end"], chunk[0]["start"] + 0.35))
        text = " ".join(w["text"] for w in chunk)
        lines.append(f"{idx}\n{start} --> {end}\n{text}\n")
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path


def write_ass(
    words: list[dict[str, Any]],
    out_path: Path,
    width: int,
    height: int,
    font_size: int,
    margin_v: int,
    words_per_chunk: int,
    video_format: str = "short",
) -> Path:
    """Write styled ASS captions (kinetic active-word highlight for Shorts, clean lower-third for Long)."""
    is_short = video_format == "short"
    outline = 5 if is_short else 3
    shadow = 2
    bg_box = 1  # outline + drop shadow
    back_colour = "&H90000000"
    primary_colour = "&H00FFFFFF"   # white (ASS uses BBGGRR)
    highlight_colour = "&H00EED322" # #22D3EE cyan in BBGGRR

    font_name = "Segoe UI" if sys.platform == "win32" else "DejaVu Sans"
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font_name},{font_size},{primary_colour},{highlight_colour},&H00120E09,{back_colour},-1,0,0,0,100,100,0,0,{bg_box},{outline},{shadow},2,60,60,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    chunks = _chunk_words(words, words_per_chunk)
    events: list[str] = []

    for chunk in chunks:
        if is_short:
            # Highlight the active spoken word in cyan for punchy Shorts retention
            for active_idx, active_word in enumerate(chunk):
                start = _fmt_ass_time(active_word["start"])
                end_val = active_word["end"]
                if active_idx + 1 < len(chunk):
                    end_val = max(end_val, chunk[active_idx + 1]["start"])
                end = _fmt_ass_time(max(end_val, active_word["start"] + 0.12))
                rendered = []
                for i, w in enumerate(chunk):
                    txt = _escape_ass(w["text"].upper())
                    if i == active_idx:
                        rendered.append(f"{{\\c{highlight_colour}\\fscx108\\fscy108}}{txt}{{\\c{primary_colour}\\fscx100\\fscy100}}")
                    else:
                        rendered.append(txt)
                events.append(f"Dialogue: 0,{start},{end},Default,,0,0,0,,{' '.join(rendered)}")
        else:
            start = _fmt_ass_time(chunk[0]["start"])
            end = _fmt_ass_time(max(chunk[-1]["end"], chunk[0]["start"] + 0.4))
            line = _escape_ass(" ".join(w["text"] for w in chunk))
            events.append(f"Dialogue: 0,{start},{end},Default,,0,0,0,,{line}")

    out_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return out_path
