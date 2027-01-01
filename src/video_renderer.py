"""FFmpeg video assembly engine for Shorts (9:16) and Long-form (16:9)."""

from __future__ import annotations

import json
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Any

import numpy as np

from .config import OUTPUT_DIR
from .thumbnail import generate_thumbnail
from .tts_captions import probe_duration, synthesize_scene_audio, write_ass, write_srt
from .visuals import ensure_logo_png, prepare_scene_visual


def _run_ffmpeg(args: list[str], cwd: Path | None = None) -> None:
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args]
    res = subprocess.run(cmd, cwd=str(cwd) if cwd else None, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg failed:\nCMD: {' '.join(cmd)}\nSTDERR: {res.stderr}")


def _generate_ambient_bed(out_wav: Path, duration_sec: float, sample_rate: int = 44100) -> Path:
    """Create a subtle, copyright-free ambient tech synth pad using numpy."""
    dur = max(duration_sec + 1.0, 2.0)
    t = np.linspace(0.0, dur, int(sample_rate * dur), endpoint=False, dtype=np.float32)

    # Soft A-minor-9th ambient chord (slowly breathing modulation)
    freqs = (110.0, 164.81, 196.0, 246.94)
    lfo = 0.65 + 0.35 * np.sin(2.0 * np.pi * 0.08 * t)
    pad = np.zeros_like(t)
    for idx, f in enumerate(freqs):
        pad += np.sin(2.0 * np.pi * f * t + idx * 0.7) * (0.25 / (idx * 0.35 + 1.0))

    # Gentle pulsing sub bass rhythm for modern tech vibe
    pulse = (0.5 + 0.5 * np.sin(2.0 * np.pi * 1.5 * t)) ** 3
    sub = np.sin(2.0 * np.pi * 55.0 * t) * 0.14 * pulse

    signal = (pad * lfo + sub) * 0.45

    # Smooth fade in/out
    fade_len = min(int(sample_rate * 1.5), len(signal) // 4)
    if fade_len > 0:
        signal[:fade_len] *= np.linspace(0.0, 1.0, fade_len, dtype=np.float32)
        signal[-fade_len:] *= np.linspace(1.0, 0.0, fade_len, dtype=np.float32)

    pcm = np.clip(signal * 32767.0, -32767, 32767).astype(np.int16)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return out_wav


def _format_chapter_ts(seconds: float) -> str:
    total = max(0, int(seconds))
    m, s = divmod(total, 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def _render_scene_video(
    asset_path: Path,
    asset_type: str,
    audio_path: Path,
    duration_sec: float,
    width: int,
    height: int,
    fps: int,
    scene_index: int,
    out_clip: Path,
) -> None:
    """Render one scene clip synced precisely to its audio duration."""
    if asset_type == "video":
        vf = (
            f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},setsar=1,fps={fps},format=yuv420p"
        )
        _run_ffmpeg([
            "-stream_loop", "-1",
            "-i", str(asset_path),
            "-i", str(audio_path),
            "-t", f"{duration_sec:.3f}",
            "-vf", vf,
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
            "-shortest",
            str(out_clip),
        ])
    else:
        # Smooth subtle Ken Burns zoom (alternating zoom-in / zoom-out per scene)
        total_frames = max(1, int(round(duration_sec * fps)))
        zoom_speed = 0.0007
        if scene_index % 2 == 0:
            z_expr = f"min(zoom+{zoom_speed:.5f},1.08)"
        else:
            z_expr = f"if(lte(zoom,1.0),1.08,max(1.001,zoom-{zoom_speed:.5f}))"

        vf = (
            f"zoompan=z='{z_expr}':d={total_frames}:"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"s={width}x{height}:fps={fps},format=yuv420p"
        )
        _run_ffmpeg([
            "-loop", "1",
            "-i", str(asset_path),
            "-i", str(audio_path),
            "-t", f"{duration_sec:.3f}",
            "-vf", vf,
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
            "-shortest",
            str(out_clip),
        ])


def build_video(
    script: dict[str, Any],
    cfg: dict[str, Any],
    use_stock: bool = True,
) -> dict[str, Any]:
    """Run the full build pipeline: TTS → Captions → Visuals → Thumbnail → Final MP4."""
    video_format = str(script.get("format", "short")).lower()
    fmt_cfg = cfg["formats"][video_format]
    width = int(fmt_cfg["width"])
    height = int(fmt_cfg["height"])
    fps = int(fmt_cfg["fps"])
    use_bg_music = bool(fmt_cfg.get("use_bg_music", True))
    bg_vol = float(fmt_cfg.get("bg_music_volume", 0.07))

    video_id = str(script["id"])
    out_dir = OUTPUT_DIR / video_id
    build_dir = out_dir / "_build"
    build_dir.mkdir(parents=True, exist_ok=True)

    scenes = script.get("scenes") or []
    if not scenes:
        raise ValueError("Script contains no scenes to render.")

    all_words: list[dict[str, Any]] = []
    chapters: list[str] = []
    scene_clips: list[Path] = []
    engines_used: set[str] = set()
    visual_modes: set[str] = set()
    cumulative_sec = 0.0

    for idx, scene in enumerate(scenes):
        narration = str(scene.get("narration") or "").strip()
        if not narration:
            continue

        # 1. Voiceover + word timings
        audio_path = build_dir / f"scene_{idx + 1:02d}.mp3"
        dur, words, engine = synthesize_scene_audio(narration, audio_path, cfg)
        engines_used.add(engine)

        # Shift word timings to global timeline
        for w in words:
            all_words.append({
                "text": w["text"],
                "start": w["start"] + cumulative_sec,
                "end": w["end"] + cumulative_sec,
            })

        # Track YouTube chapter timestamp
        chapter_title = str(scene.get("chapter") or f"Part {idx + 1}").strip()
        chapters.append(f"{_format_chapter_ts(cumulative_sec)} {chapter_title}")

        # 2. Visual asset (Pexels stock clip or procedural Tech & AI slide)
        asset_path, asset_type = prepare_scene_visual(
            scene, idx, len(scenes), width, height, cfg, build_dir,
            video_format=video_format, use_stock=use_stock,
        )
        visual_modes.add(asset_type)

        # 3. Render individual scene clip
        clip_path = build_dir / f"clip_{idx + 1:02d}.mp4"
        _render_scene_video(asset_path, asset_type, audio_path, dur, width, height, fps, idx, clip_path)
        scene_clips.append(clip_path)
        cumulative_sec += probe_duration(clip_path)

    # 4. Concatenate scene clips
    concat_file = build_dir / "concat.txt"
    concat_lines = [f"file '{p.name}'" for p in scene_clips]
    concat_file.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

    raw_video = build_dir / "raw_concat.mp4"
    _run_ffmpeg(
        ["-f", "concat", "-safe", "0", "-i", concat_file.name, "-c", "copy", raw_video.name],
        cwd=build_dir,
    )

    # 5. Write SRT & styled ASS captions
    srt_path = out_dir / "captions.srt"
    ass_path = out_dir / "captions.ass"
    write_srt(all_words, srt_path, words_per_chunk=int(fmt_cfg.get("caption_words_per_chunk", 5)))
    write_ass(
        all_words,
        ass_path,
        width=width,
        height=height,
        font_size=int(fmt_cfg.get("caption_font_size", 64)),
        margin_v=int(fmt_cfg.get("caption_margin_v", 320)),
        words_per_chunk=int(fmt_cfg.get("caption_words_per_chunk", 4)),
        video_format=video_format,
    )

    # Copy captions into build_dir so FFmpeg uses a clean relative filename (Windows safe)
    local_ass = build_dir / "captions.ass"
    local_ass.write_text(ass_path.read_text(encoding="utf-8"), encoding="utf-8")

    # 6. Burn captions + overlay channel logo + mix subtle royalty-free background music bed
    final_mp4 = out_dir / "final.mp4"
    total_dur = probe_duration(raw_video)

    logo_file = ensure_logo_png(cfg)
    local_logo: Path | None = None
    if logo_file and logo_file.exists():
        local_logo = build_dir / "logo.png"
        shutil.copy2(logo_file, local_logo)
    logo_pos = "48:96" if video_format == "short" else "W-w-56:48"

    if use_bg_music:
        bg_wav = build_dir / "bg_ambient.wav"
        _generate_ambient_bed(bg_wav, total_dur)
        ff_inputs = ["-i", raw_video.name, "-i", bg_wav.name]
        if local_logo:
            ff_inputs += ["-i", local_logo.name]
            v_filter = f"[0:v]ass={local_ass.name}[vc];[vc][2:v]overlay={logo_pos}[v];"
        else:
            v_filter = f"[0:v]ass={local_ass.name}[v];"
        _run_ffmpeg(
            [
                *ff_inputs,
                "-filter_complex",
                f"{v_filter}"
                f"[0:a]volume=1.0[voice];"
                f"[1:a]volume={bg_vol:.3f}[bg];"
                f"[voice][bg]amix=inputs=2:duration=first:dropout_transition=2[a]",
                "-map", "[v]",
                "-map", "[a]",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
                str(final_mp4),
            ],
            cwd=build_dir,
        )
    else:
        if local_logo:
            _run_ffmpeg(
                [
                    "-i", raw_video.name,
                    "-i", local_logo.name,
                    "-filter_complex", f"[0:v]ass={local_ass.name}[vc];[vc][1:v]overlay={logo_pos}[v]",
                    "-map", "[v]",
                    "-map", "0:a",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
                    "-c:a", "copy", "-movflags", "+faststart",
                    str(final_mp4),
                ],
                cwd=build_dir,
            )
        else:
            _run_ffmpeg(
                [
                    "-i", raw_video.name,
                    "-vf", f"ass={local_ass.name}",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
                    "-c:a", "copy", "-movflags", "+faststart",
                    str(final_mp4),
                ],
                cwd=build_dir,
            )

    # 7. Generate 1280x720 high-CTR thumbnail
    thumb_path = out_dir / "thumbnail.png"
    generate_thumbnail(script, cfg, thumb_path)

    # 8. Save chapters & upload-ready metadata JSON
    chapters_text = "\n".join(chapters)
    (out_dir / "chapters.txt").write_text(chapters_text + "\n", encoding="utf-8")

    description = str(script.get("description") or "").strip()
    if video_format == "long" and chapters:
        description = f"{description}\n\nChapters:\n{chapters_text}"

    metadata = {
        "id": video_id,
        "format": video_format,
        "title": script["title"],
        "description": description,
        "tags": script.get("tags", []),
        "comment_prompt": script.get("comment_prompt", ""),
        "subscribe_url": script.get("subscribe_url", ""),
        "category_id": script.get("category_id", "28"),
        "made_for_kids": script.get("made_for_kids", False),
        "contains_synthetic_media": script.get("contains_synthetic_media", True),
        "privacy_status": cfg.get("channel", {}).get("default_privacy", "private"),
        "duration_sec": round(total_dur, 2),
        "resolution": f"{width}x{height}",
        "tts_engines": sorted(engines_used),
        "visual_modes": sorted(visual_modes),
        "video_path": str(final_mp4),
        "thumbnail_path": str(thumb_path),
        "captions_srt_path": str(srt_path),
        "chapters": chapters,
    }
    meta_path = out_dir / "metadata.json"
    meta_path.write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")

    return metadata
