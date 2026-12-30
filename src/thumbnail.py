"""High-contrast 1280x720 Tech & AI YouTube thumbnail generator."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .config import ROOT_DIR, hex_to_rgb, resolve_font


def _font(path: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        if path:
            return ImageFont.truetype(path, size)
    except Exception:
        pass
    return ImageFont.load_default()


def _wrap(draw: ImageDraw.ImageDraw, text: str, font: Any, max_w: int) -> list[str]:
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    cur = words[0]
    for w in words[1:]:
        trial = f"{cur} {w}"
        bb = draw.textbbox((0, 0), trial, font=font)
        if (bb[2] - bb[0]) <= max_w:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


def generate_thumbnail(
    script: dict[str, Any],
    cfg: dict[str, Any],
    out_path: Path,
) -> Path:
    """Render a crisp 1280x720 PNG thumbnail designed for high CTR."""
    width, height = 1280, 720
    theme = cfg.get("theme", {})
    accent1 = hex_to_rgb(theme.get("accent_primary", "#22D3EE"))
    accent2 = hex_to_rgb(theme.get("accent_secondary", "#8B5CF6"))
    accent_alert = hex_to_rgb(theme.get("accent_alert", "#F59E0B"))
    top = np.array(hex_to_rgb(theme.get("background_top", "#090D16")), dtype=np.float32)
    bot = np.array(hex_to_rgb(theme.get("background_bottom", "#0F172A")), dtype=np.float32)

    gw, gh = 256, 144
    yy, xx = np.mgrid[0:gh, 0:gw].astype(np.float32)
    xn = xx / (gw - 1)
    yn = yy / (gh - 1)
    arr = top[None, None, :] * (1.0 - xn[:, :, None]) + bot[None, None, :] * xn[:, :, None]

    glow1 = np.exp(-((xn - 0.82) ** 2 + (yn - 0.35) ** 2) / 0.14)
    glow2 = np.exp(-((xn - 0.16) ** 2 + (yn - 0.82) ** 2) / 0.18)
    arr += glow1[:, :, None] * np.array(accent1, dtype=np.float32)[None, None, :] * 0.55
    arr += glow2[:, :, None] * np.array(accent2, dtype=np.float32)[None, None, :] * 0.45
    base = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB").resize((width, height), Image.Resampling.BICUBIC).convert("RGBA")

    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    # Diagonal grid lines for tech energy
    for gx in range(0, width, 64):
        draw.line([(gx, 0), (gx, height)], fill=(255, 255, 255, 16), width=1)
    for gy in range(0, height, 64):
        draw.line([(0, gy), (width, gy)], fill=(255, 255, 255, 16), width=1)

    # Right-side futuristic glowing emblem (uses brand icon if configured)
    cx, cy = 1020, 360
    for r, alpha, col in [(225, 45, accent1), (165, 90, accent2), (108, 175, accent1)]:
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(*col, alpha), width=6)
    bold_path = resolve_font(cfg, bold=True)
    icon_rel = str(cfg.get("channel", {}).get("logo_icon_path") or "").strip()
    icon_file = None
    if icon_rel:
        ip = Path(icon_rel)
        cand = ip if ip.is_absolute() else (ROOT_DIR / ip)
        if cand.exists():
            icon_file = cand
    if icon_file:
        from .visuals import _circular_icon

        emblem_d = 212
        emblem = _circular_icon(icon_file, emblem_d)
        overlay.alpha_composite(emblem, dest=(cx - emblem_d // 2, cy - emblem_d // 2))
        draw.ellipse([cx - emblem_d // 2, cy - emblem_d // 2, cx + emblem_d // 2, cy + emblem_d // 2], outline=(*accent1, 220), width=5)
    else:
        ai_font = _font(bold_path, 94)
        draw.text((cx, cy), "AI", font=ai_font, fill=(255, 255, 255, 240), anchor="mm")

    # Top badge pill
    badge = str(script.get("thumbnail_badge") or "NEW AI").upper()[:18]
    badge_font = _font(bold_path, 36)
    bb = draw.textbbox((0, 0), badge, font=badge_font)
    badge_w = (bb[2] - bb[0]) + 60
    badge_h = (bb[3] - bb[1]) + 32
    draw.rounded_rectangle([72, 76, 72 + badge_w, 76 + badge_h], radius=14, fill=(*accent_alert, 255))
    draw.text((72 + badge_w // 2, 76 + badge_h // 2), badge, font=badge_font, fill=(9, 13, 22, 255), anchor="mm")

    # Main high-impact headline
    headline = str(script.get("thumbnail_text") or script.get("title") or "AI EXPLAINED").upper()
    head_size = 98
    head_font = _font(bold_path, head_size)
    lines = _wrap(draw, headline, head_font, 760)
    if len(lines) > 3:
        head_size = 76
        head_font = _font(bold_path, head_size)
        lines = _wrap(draw, headline, head_font, 760)[:3]

    # Soft shadow layer
    shadow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(shadow)
    y = 195
    lh = int(head_size * 1.12)
    for idx, line in enumerate(lines):
        sdraw.text((76, y + idx * lh + 8), line, font=head_font, fill=(0, 0, 0, 220))
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=10))
    base = Image.alpha_composite(base, shadow)

    for idx, line in enumerate(lines):
        fill = (*accent1, 255) if idx == len(lines) - 1 else (255, 255, 255, 255)
        draw.text((72, y + idx * lh), line, font=head_font, fill=fill, stroke_width=4, stroke_fill=(9, 13, 22, 255))

    # Channel logo badge bottom left
    from .visuals import ensure_logo_png

    logo_file = ensure_logo_png(cfg)
    if logo_file and logo_file.exists():
        logo_img = Image.open(logo_file).convert("RGBA")
        # Scale up slightly for strong thumbnail legibility
        scale_h = 70
        scale_w = int(round(logo_img.width * (scale_h / logo_img.height)))
        logo_img = logo_img.resize((scale_w, scale_h), Image.Resampling.LANCZOS)
        overlay.alpha_composite(logo_img, dest=(72, height - 48 - scale_h))
    else:
        ch_name = cfg.get("channel", {}).get("name", "DigitalAIAcademy")
        ch_font = _font(bold_path, 28)
        cb = draw.textbbox((0, 0), ch_name, font=ch_font)
        ch_w = (cb[2] - cb[0]) + 46
        ch_h = (cb[3] - cb[1]) + 32
        ch_y2 = height - 48
        ch_y1 = ch_y2 - ch_h
        draw.rounded_rectangle([72, ch_y1, 72 + ch_w, ch_y2], radius=12, fill=(15, 23, 42, 220), outline=(*accent1, 180), width=2)
        draw.text((72 + ch_w // 2, (ch_y1 + ch_y2) // 2), ch_name, font=ch_font, fill=(248, 250, 252, 240), anchor="mm")

    # Crisp frame border
    draw.rectangle([0, 0, width - 1, height - 1], outline=(*accent1, 120), width=8)

    final = Image.alpha_composite(base, overlay).convert("RGB")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    final.save(out_path, format="PNG")
    return out_path
