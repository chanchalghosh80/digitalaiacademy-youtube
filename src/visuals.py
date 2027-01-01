"""Visual asset engine: optional Pexels HD stock + original cyber/tech procedural slides."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .config import ROOT_DIR, get_env, hex_to_rgb, resolve_font

SCENE_ACCENTS = [
    ("#22D3EE", "#8B5CF6"),  # Cyan / Violet
    ("#38BDF8", "#6366F1"),  # Sky / Indigo
    ("#34D399", "#0EA5E9"),  # Emerald / Sky
    ("#A78BFA", "#EC4899"),  # Violet / Pink
    ("#F59E0B", "#22D3EE"),  # Amber / Cyan
]


def _circular_icon(icon_path: Path, size: int) -> Image.Image:
    """Crop an image into a crisp anti-aliased circular RGBA icon."""
    src = Image.open(icon_path).convert("RGBA")
    side = min(src.width, src.height)
    left = (src.width - side) // 2
    top = (src.height - side) // 2
    cropped = src.crop((left, top, left + side, top + side)).resize((size, size), Image.Resampling.LANCZOS)
    mask = Image.new("L", (size, size), 0)
    mdraw = ImageDraw.Draw(mask)
    mdraw.ellipse([0, 0, size - 1, size - 1], fill=255)
    cropped.putalpha(mask)
    return cropped


def ensure_logo_png(cfg: dict[str, Any], out_path: Path | None = None, force: bool = False) -> Path | None:
    """Return path to the channel logo PNG, generating a crisp default if missing."""
    channel = cfg.get("channel", {})
    if not channel.get("logo_enabled", True):
        return None
    logo_rel = str(channel.get("logo_path") or "assets/logo.png").strip()
    logo_text = str(channel.get("logo_text") or channel.get("name") or "").strip()
    if out_path is None:
        p = Path(logo_rel)
        out_path = p if p.is_absolute() else (ROOT_DIR / p)
    if out_path.exists() and not force:
        return out_path
    if not logo_text:
        return None

    icon_rel = str(channel.get("logo_icon_path") or "").strip()
    icon_file: Path | None = None
    if icon_rel:
        ip = Path(icon_rel)
        cand = ip if ip.is_absolute() else (ROOT_DIR / ip)
        if cand.exists():
            icon_file = cand

    theme = cfg.get("theme", {})
    accent1 = hex_to_rgb(theme.get("accent_primary", "#22D3EE"))
    accent2 = hex_to_rgb(theme.get("accent_secondary", "#8B5CF6"))
    text_primary = hex_to_rgb(theme.get("text_primary", "#F8FAFC"))
    initials = str(channel.get("logo_initials") or "".join(w[0] for w in logo_text.split()[:2])).upper()[:3]
    label = logo_text

    font_bold_path = resolve_font(cfg, bold=True)
    # Render at 2x resolution then downsample for super crisp anti-aliased edges
    scale = 2
    pill_h = 64 * scale
    icon_d = 48 * scale
    pad_l = 9 * scale
    pad_r = 26 * scale
    gap = 14 * scale

    tmp_img = Image.new("RGBA", (1800, 300), (0, 0, 0, 0))
    tdraw = ImageDraw.Draw(tmp_img)
    label_font = _load_font(font_bold_path, 26 * scale)
    init_font = _load_font(font_bold_path, 21 * scale)
    lbox = tdraw.textbbox((0, 0), label, font=label_font)
    lw = lbox[2] - lbox[0]

    pill_w = pad_l + icon_d + gap + lw + pad_r
    img = Image.new("RGBA", (pill_w, pill_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Dark translucent pill with cyan accent border
    draw.rounded_rectangle(
        [1, 1, pill_w - 2, pill_h - 2],
        radius=pill_h // 2,
        fill=(9, 13, 22, 224),
        outline=(*accent1, 215),
        width=2 * scale,
    )

    # Circular brand icon (uploaded logo image if available, else monogram badge)
    ix1 = pad_l
    iy1 = (pill_h - icon_d) // 2
    ix2 = ix1 + icon_d
    iy2 = iy1 + icon_d
    if icon_file:
        icon_rgba = _circular_icon(icon_file, icon_d)
        img.alpha_composite(icon_rgba, dest=(ix1, iy1))
        draw.ellipse([ix1, iy1, ix2, iy2], outline=(*accent1, 255), width=2 * scale)
    else:
        draw.ellipse([ix1, iy1, ix2, iy2], fill=(*accent2, 240), outline=(*accent1, 255), width=2 * scale)
        draw.text(
            ((ix1 + ix2) // 2, (iy1 + iy2) // 2 - scale),
            initials,
            font=init_font,
            fill=(255, 255, 255, 255),
            anchor="mm",
        )

    # Crisp brand name text
    tx = ix2 + gap
    ty = pill_h // 2 - scale
    draw.text((tx, ty), label, font=label_font, fill=(*text_primary, 250), anchor="lm")

    final = img.resize((pill_w // scale, pill_h // scale), Image.Resampling.LANCZOS)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    final.save(out_path, format="PNG")
    return out_path


def _draw_diagram_panel(
    draw: ImageDraw.ImageDraw,
    diagram: dict[str, Any],
    panel: tuple[int, int, int, int],
    accent1: tuple[int, int, int],
    accent2: tuple[int, int, int],
    text_primary: tuple[int, int, int],
    text_muted: tuple[int, int, int],
    font_bold_path: str,
    font_reg_path: str,
) -> None:
    """Draw a crisp technical diagram (flow | layers | comparison) inside panel=(x1,y1,x2,y2)."""
    x1, y1, x2, y2 = panel
    pw, ph = x2 - x1, y2 - y1
    dtype = str(diagram.get("type") or "flow").lower().strip()
    dtitle = str(diagram.get("title") or "SYSTEM DIAGRAM").upper()[:36]
    nodes = [str(n).strip() for n in (diagram.get("nodes") or []) if str(n).strip()][:6]
    if not nodes:
        return

    draw.rounded_rectangle([x1, y1, x2, y2], radius=24, fill=(9, 13, 22, 232), outline=(*accent1, 155), width=2)
    title_font = _load_font(font_bold_path, 22)
    draw.text((x1 + 30, y1 + 32), f"DIAGRAM // {dtitle}", font=title_font, fill=(*accent1, 235), anchor="lm")
    draw.line([(x1 + 26, y1 + 56), (x2 - 26, y1 + 56)], fill=(148, 163, 184, 65), width=1)

    inner_top = y1 + 78
    inner_bot = y2 - 30
    inner_h = max(120, inner_bot - inner_top)
    node_font = _load_font(font_bold_path, 22)
    sub_font = _load_font(font_reg_path, 19)

    if dtype == "comparison" and len(nodes) >= 2:
        # Clean 2-column comparison boxes with VS badge
        col_gap = 30
        col_w = (pw - 64 - col_gap) // 2
        left_items = nodes[0::2]
        right_items = nodes[1::2]
        for ci, (items, col_accent, label) in enumerate([
            (left_items, accent1, "OPTION A"),
            (right_items, accent2, "OPTION B"),
        ]):
            cx1 = x1 + 32 + ci * (col_w + col_gap)
            cx2 = cx1 + col_w
            draw.rounded_rectangle([cx1, inner_top + 10, cx2, inner_bot - 10], radius=18, fill=(15, 23, 42, 225), outline=(*col_accent, 175), width=2)
            draw.text(((cx1 + cx2) // 2, inner_top + 42), label, font=title_font, fill=(*col_accent, 240), anchor="mm")
            draw.line([(cx1 + 20, inner_top + 66), (cx2 - 20, inner_top + 66)], fill=(*col_accent, 90), width=1)
            row_y = inner_top + 104
            step_y = max(62, (inner_bot - inner_top - 130) // max(len(items), 1))
            for item in items:
                wrapped = _wrap_text(draw, item, sub_font, col_w - 36)[:2]
                for wi, wl in enumerate(wrapped):
                    draw.text(((cx1 + cx2) // 2, row_y + wi * 24), wl, font=sub_font, fill=(*text_primary, 240), anchor="mm")
                row_y += step_y
        # Center VS badge
        vx, vy = (x1 + x2) // 2, (inner_top + inner_bot) // 2
        draw.ellipse([vx - 24, vy - 24, vx + 24, vy + 24], fill=(17, 24, 39, 255), outline=(*text_primary, 210), width=2)
        draw.text((vx, vy), "VS", font=_load_font(font_bold_path, 18), fill=(*text_primary, 255), anchor="mm")
    elif dtype == "layers":
        # Stacked architecture / neural-network layers with vertical connectors
        count = len(nodes)
        gap = 22
        box_h = max(48, min(86, (inner_h - gap * (count - 1) - 24) // count))
        total_h = count * box_h + (count - 1) * gap
        cur_y = inner_top + (inner_h - total_h) // 2
        for i, node in enumerate(nodes):
            col = accent1 if i % 2 == 0 else accent2
            inset = 46 + (i if i < count // 2 else count - 1 - i) * 18
            bx1 = x1 + min(inset, pw // 6)
            bx2 = x2 - min(inset, pw // 6)
            draw.rounded_rectangle([bx1, cur_y, bx2, cur_y + box_h], radius=16, fill=(15, 23, 42, 235), outline=(*col, 215), width=3)
            # Subtle neural nodes on left/right inside box
            for dot_x in (bx1 + 26, bx2 - 26):
                draw.ellipse([dot_x - 6, cur_y + box_h // 2 - 6, dot_x + 6, cur_y + box_h // 2 + 6], fill=(*col, 240))
            txt = node if len(node) <= 34 else node[:31] + "..."
            draw.text(((bx1 + bx2) // 2, cur_y + box_h // 2), txt, font=node_font, fill=(*text_primary, 250), anchor="mm")
            if i < count - 1:
                mx = (x1 + x2) // 2
                draw.line([(mx, cur_y + box_h), (mx, cur_y + box_h + gap)], fill=(*accent1, 200), width=3)
                draw.polygon([(mx - 7, cur_y + box_h + gap - 10), (mx + 7, cur_y + box_h + gap - 10), (mx, cur_y + box_h + gap)], fill=(*accent1, 220))
            cur_y += box_h + gap
    else:
        # Clean vertical pipeline flowchart with numbered steps & directional arrows
        count = len(nodes)
        gap = 26
        box_h = max(50, min(88, (inner_h - gap * (count - 1) - 18) // count))
        total_h = count * box_h + (count - 1) * gap
        cur_y = inner_top + (inner_h - total_h) // 2
        bx1, bx2 = x1 + 42, x2 - 42
        for i, node in enumerate(nodes):
            col = accent1 if i % 2 == 0 else accent2
            draw.rounded_rectangle([bx1, cur_y, bx2, cur_y + box_h], radius=16, fill=(15, 23, 42, 235), outline=(*col, 205), width=2)
            # Step circle
            cx, cy = bx1 + 32, cur_y + box_h // 2
            draw.ellipse([cx - 17, cy - 17, cx + 17, cy + 17], fill=(*col, 245))
            draw.text((cx, cy), str(i + 1), font=_load_font(font_bold_path, 19), fill=(9, 13, 22, 255), anchor="mm")
            txt = node if len(node) <= 34 else node[:31] + "..."
            draw.text((bx1 + 66, cy), txt, font=node_font, fill=(*text_primary, 248), anchor="lm")
            if i < count - 1:
                mx = (bx1 + bx2) // 2
                draw.line([(mx, cur_y + box_h), (mx, cur_y + box_h + gap - 6)], fill=(*text_muted, 210), width=3)
                draw.polygon([(mx - 8, cur_y + box_h + gap - 11), (mx + 8, cur_y + box_h + gap - 11), (mx, cur_y + box_h + gap)], fill=(*accent1, 240))
            cur_y += box_h + gap


def _draw_derivation_panel(
    draw: ImageDraw.ImageDraw,
    steps: list[str],
    panel: tuple[int, int, int, int],
    accent1: tuple[int, int, int],
    accent2: tuple[int, int, int],
    text_primary: tuple[int, int, int],
    text_muted: tuple[int, int, int],
    font_bold_path: str,
    mono_path: str,
) -> None:
    """Draw a clean multi-step mathematical derivation board inside panel=(x1,y1,x2,y2)."""
    x1, y1, x2, y2 = panel
    pw = x2 - x1
    draw.rounded_rectangle([x1, y1, x2, y2], radius=24, fill=(8, 30, 50, 236), outline=(*accent1, 185), width=2)
    title_font = _load_font(font_bold_path, 22)
    draw.text((x1 + 30, y1 + 32), "MATHEMATICAL DERIVATION", font=title_font, fill=(125, 211, 252, 245), anchor="lm")
    draw.line([(x1 + 26, y1 + 56), (x2 - 26, y1 + 56)], fill=(*accent1, 95), width=1)

    eq_font = _load_font(mono_path, 21)
    step_lbl_font = _load_font(font_bold_path, 18)
    cur_y = y1 + 80
    clean_steps = [str(s).strip() for s in steps if str(s).strip()][:7]
    step_gap = 18
    for idx, line in enumerate(clean_steps):
        if cur_y > y2 - 64:
            break
        wrapped = _wrap_text(draw, line, eq_font, pw - 92)[:2]
        box_h = 34 + len(wrapped) * 28
        col = accent1 if idx == len(clean_steps) - 1 else accent2
        draw.rounded_rectangle([x1 + 26, cur_y, x2 - 26, cur_y + box_h], radius=14, fill=(9, 13, 22, 215), outline=(*col, 145), width=2)
        draw.text((x1 + 42, cur_y + 18), f"STEP {idx + 1}", font=step_lbl_font, fill=(*col, 240), anchor="lm")
        for wi, wl in enumerate(wrapped):
            draw.text((x1 + 42, cur_y + 44 + wi * 26), wl, font=eq_font, fill=(*text_primary, 250), anchor="lm")
        cur_y += box_h + step_gap


def _resolve_mono_font() -> str:
    """Return an existing monospace font path for code/formula rendering."""
    candidates = [
        "C:/Windows/Fonts/consolab.ttf",
        "C:/Windows/Fonts/consola.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            return path
    return ""


def _load_font(path: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        if path:
            return ImageFont.truetype(path, size)
    except Exception:
        pass
    return ImageFont.load_default()


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font: Any, max_width: int) -> list[str]:
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    cur = words[0]
    for word in words[1:]:
        trial = f"{cur} {word}"
        bbox = draw.textbbox((0, 0), trial, font=font)
        if (bbox[2] - bbox[0]) <= max_width:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    lines.append(cur)
    return lines


def _fetch_pexels_video(query: str, out_path: Path, orientation: str) -> Path | None:
    """Download a free HD stock clip from Pexels if PEXELS_API_KEY is configured."""
    api_key = get_env("PEXELS_API_KEY")
    if not api_key:
        return None
    try:
        resp = requests.get(
            "https://api.pexels.com/videos/search",
            headers={"Authorization": api_key},
            params={"query": query, "orientation": orientation, "per_page": 3, "size": "medium"},
            timeout=12,
        )
        if not resp.ok:
            return None
        videos = resp.json().get("videos", [])
        if not videos:
            return None
        files = videos[0].get("video_files", [])
        # Pick highest reasonable HD mp4 without grabbing huge 4K files
        candidates = [f for f in files if f.get("file_type") == "video/mp4" and (f.get("width") or 0) <= 1920]
        if not candidates:
            return None
        best = sorted(candidates, key=lambda f: f.get("width") or 0, reverse=True)[0]
        dl = requests.get(best["link"], timeout=25)
        if dl.ok and len(dl.content) > 50_000:
            out_path.write_bytes(dl.content)
            return out_path
    except Exception:
        pass
    return None


def _build_gradient_canvas(
    width: int,
    height: int,
    top_hex: str,
    bottom_hex: str,
    accent1_hex: str,
    accent2_hex: str,
    scene_index: int,
) -> Image.Image:
    """Render a smooth dark cyber gradient with subtle radial glow orbs."""
    top = np.array(hex_to_rgb(top_hex), dtype=np.float32)
    bot = np.array(hex_to_rgb(bottom_hex), dtype=np.float32)
    a1 = np.array(hex_to_rgb(accent1_hex), dtype=np.float32)
    a2 = np.array(hex_to_rgb(accent2_hex), dtype=np.float32)

    # Downsample grid for ultra-fast smooth numpy generation, then resize cleanly
    gw, gh = 240, max(135, int(240 * height / width))
    yy, xx = np.mgrid[0:gh, 0:gw].astype(np.float32)
    yn = yy / max(gh - 1, 1)
    xn = xx / max(gw - 1, 1)

    img = top[None, None, :] * (1.0 - yn[:, :, None]) + bot[None, None, :] * yn[:, :, None]

    # Shift glow orb positions per scene so each slide feels alive
    c1x = 0.22 + (scene_index % 3) * 0.28
    c1y = 0.18 + (scene_index % 2) * 0.14
    d1 = np.exp(-((xn - c1x) ** 2 + (yn - c1y) ** 2) / 0.16)

    c2x = 0.80 - (scene_index % 3) * 0.24
    c2y = 0.78 - (scene_index % 2) * 0.18
    d2 = np.exp(-((xn - c2x) ** 2 + (yn - c2y) ** 2) / 0.20)

    img += d1[:, :, None] * a1[None, None, :] * 0.28
    img += d2[:, :, None] * a2[None, None, :] * 0.22
    img = np.clip(img, 0, 255).astype(np.uint8)

    base = Image.fromarray(img, mode="RGB").resize((width, height), Image.Resampling.BICUBIC)
    return base.convert("RGBA")


def render_tech_slide(
    scene: dict[str, Any],
    scene_index: int,
    total_scenes: int,
    width: int,
    height: int,
    cfg: dict[str, Any],
    out_path: Path,
    video_format: str = "short",
) -> Path:
    """Create a polished Tech & AI graphic slide PNG (1080x1920 or 1920x1080)."""
    theme = cfg.get("theme", {})
    accent1_hex, accent2_hex = SCENE_ACCENTS[scene_index % len(SCENE_ACCENTS)]
    accent1 = hex_to_rgb(accent1_hex)
    accent2 = hex_to_rgb(accent2_hex)
    text_primary = hex_to_rgb(theme.get("text_primary", "#F8FAFC"))
    text_muted = hex_to_rgb(theme.get("text_muted", "#94A3B8"))
    channel_name = cfg.get("channel", {}).get("name", "DigitalAIAcademy")

    canvas = _build_gradient_canvas(
        width,
        height,
        theme.get("background_top", "#090D16"),
        theme.get("background_bottom", "#0F172A"),
        accent1_hex,
        accent2_hex,
        scene_index,
    )

    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    # Subtle cyber grid
    step = 90 if video_format == "short" else 80
    for gx in range(0, width, step):
        draw.line([(gx, 0), (gx, height)], fill=(148, 163, 184, 18), width=1)
    for gy in range(0, height, step):
        draw.line([(0, gy), (width, gy)], fill=(148, 163, 184, 18), width=1)

    # Geometric HUD ring decoration
    ring_r = int(min(width, height) * (0.34 if video_format == "short" else 0.30))
    ring_cx = width - int(ring_r * 0.25) if video_format == "long" else width // 2
    ring_cy = int(height * 0.38) if video_format == "long" else int(height * 0.22)
    draw.ellipse(
        [ring_cx - ring_r, ring_cy - ring_r, ring_cx + ring_r, ring_cy + ring_r],
        outline=(*accent1, 40),
        width=3,
    )
    draw.ellipse(
        [ring_cx - int(ring_r * 0.72), ring_cy - int(ring_r * 0.72), ring_cx + int(ring_r * 0.72), ring_cy + int(ring_r * 0.72)],
        outline=(*accent2, 32),
        width=2,
    )

    font_bold_path = resolve_font(cfg, bold=True)
    font_reg_path = resolve_font(cfg, bold=False)

    is_short = video_format == "short"
    pad_x = 76 if is_short else 110
    top_y = 110 if is_short else 72

    # Header bar: channel pill + scene counter (keeps corner clear when logo overlay is active)
    logo_active = ensure_logo_png(cfg) is not None
    badge_font = _load_font(font_bold_path, 30 if is_short else 26)
    channel_text = channel_name
    cb = draw.textbbox((0, 0), channel_text, font=badge_font)
    cw, ch = cb[2] - cb[0], cb[3] - cb[1]
    pill_h = ch + 30
    pill_x2 = pad_x + cw + 48
    if not (is_short and logo_active):
        draw.rounded_rectangle(
            [pad_x, top_y, pill_x2, top_y + pill_h],
            radius=pill_h // 2,
            fill=(*accent1, 36),
            outline=(*accent1, 180),
            width=2,
        )
        draw.text(((pad_x + pill_x2) // 2, top_y + pill_h // 2), channel_text, font=badge_font, fill=(*accent1, 255), anchor="mm")

    counter_text = f"0{scene_index + 1} / 0{total_scenes}" if total_scenes < 10 else f"{scene_index + 1:02d} / {total_scenes:02d}"
    counter_y = top_y + pill_h // 2 if (is_short or not logo_active) else (top_y + 92)
    draw.text((width - pad_x, counter_y), counter_text, font=badge_font, fill=(*text_muted, 230), anchor="rm")

    # Chapter label
    chapter = str(scene.get("chapter") or scene.get("role") or "INSIGHT").upper()
    chap_font = _load_font(font_bold_path, 32 if is_short else 28)
    chap_y = top_y + (165 if is_short else 120)
    draw.rectangle([pad_x, chap_y + 6, pad_x + 10, chap_y + 38], fill=(*accent2, 255))
    draw.text((pad_x + 26, chap_y), chapter, font=chap_font, fill=(*accent2, 255))

    # Main headline
    headline = str(scene.get("headline") or "").upper()
    head_size = 78 if is_short else 74
    head_font = _load_font(font_bold_path, head_size)
    max_head_w = width - (pad_x * 2) if is_short else int(width * 0.56)
    head_lines = _wrap_text(draw, headline, head_font, max_head_w)[:3]
    y_cursor = chap_y + (76 if is_short else 66)
    line_h = int(head_size * 1.18)

    # Subtle glow behind headline
    glow_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow_layer)
    for idx, line in enumerate(head_lines):
        gdraw.text((pad_x, y_cursor + idx * line_h), line, font=head_font, fill=(*accent1, 60))
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(radius=14))
    canvas = Image.alpha_composite(canvas, glow_layer)

    for idx, line in enumerate(head_lines):
        draw.text((pad_x, y_cursor + idx * line_h), line, font=head_font, fill=(*text_primary, 255))
    y_cursor += len(head_lines) * line_h + 36

    # Accent divider bar
    draw.rounded_rectangle([pad_x, y_cursor, pad_x + 180, y_cursor + 8], radius=4, fill=(*accent1, 255))
    y_cursor += 58

    # Bullet insight cards
    bullets = [str(b).strip() for b in (scene.get("bullets") or []) if str(b).strip()][:4]
    key_formula = str(scene.get("key_formula") or "").strip()
    code_snippet = str(scene.get("code_snippet") or "").strip()
    diagram = scene.get("diagram") if isinstance(scene.get("diagram"), dict) else None
    math_derivation = scene.get("math_derivation") if isinstance(scene.get("math_derivation"), list) else []
    mono_path = _resolve_mono_font() or font_bold_path

    bullet_font = _load_font(font_reg_path, 42 if is_short else 34)
    card_w = width - (pad_x * 2) if is_short else int(width * 0.56)
    card_pad_y = 26 if is_short else 20
    card_gap = 22 if is_short else 18
    bottom_limit = height - (560 if is_short else 185)
    reserve_formula = (130 if is_short else 110) if key_formula else 0

    for bullet in bullets:
        b_lines = _wrap_text(draw, bullet, bullet_font, card_w - 96)[:2]
        b_line_h = int((42 if is_short else 34) * 1.28)
        card_h = len(b_lines) * b_line_h + card_pad_y * 2
        if y_cursor + card_h > bottom_limit - reserve_formula:
            break
        draw.rounded_rectangle(
            [pad_x, y_cursor, pad_x + card_w, y_cursor + card_h],
            radius=22,
            fill=(15, 23, 42, 200),
            outline=(*accent1, 95),
            width=2,
        )
        # Cyan dot indicator
        dot_y = y_cursor + card_h // 2
        draw.ellipse([pad_x + 28, dot_y - 9, pad_x + 46, dot_y + 9], fill=(*accent1, 255))
        for li, bl in enumerate(b_lines):
            line_center_y = y_cursor + card_pad_y + int((li + 0.5) * b_line_h)
            draw.text(
                (pad_x + 68, line_center_y),
                bl,
                font=bullet_font,
                fill=(*text_primary, 240),
                anchor="lm",
            )
        y_cursor += card_h + card_gap

    # Optional highlighted formula card for study tutorials
    if key_formula and y_cursor + 90 <= bottom_limit:
        f_font = _load_font(mono_path, 34 if is_short else 30)
        f_lines = _wrap_text(draw, key_formula, f_font, card_w - 64)[:2]
        f_lh = int((34 if is_short else 30) * 1.32)
        f_h = len(f_lines) * f_lh + 44
        if y_cursor + f_h <= bottom_limit + 20:
            draw.rounded_rectangle(
                [pad_x, y_cursor, pad_x + card_w, y_cursor + f_h],
                radius=20,
                fill=(8, 47, 73, 210),
                outline=(*accent1, 210),
                width=3,
            )
            for li, fl in enumerate(f_lines):
                draw.text(
                    (pad_x + 32, y_cursor + 22 + int((li + 0.5) * f_lh)),
                    fl,
                    font=f_font,
                    fill=(125, 211, 252, 255),
                    anchor="lm",
                )
            y_cursor += f_h + card_gap

    # On Shorts, render a compact Python snippet card if present and space remains
    if is_short and code_snippet and y_cursor + 170 <= bottom_limit + 40:
        c_lines = [ln.rstrip() for ln in code_snippet.splitlines()][:6]
        c_font = _load_font(mono_path, 25)
        c_lh = 35
        c_h = len(c_lines) * c_lh + 72
        if y_cursor + c_h <= height - 470:
            draw.rounded_rectangle(
                [pad_x, y_cursor, pad_x + card_w, y_cursor + c_h],
                radius=20,
                fill=(9, 13, 22, 238),
                outline=(*accent2, 165),
                width=2,
            )
            for di, dcol in enumerate([(248, 113, 113), (251, 191, 36), (52, 211, 153)]):
                dx = pad_x + 30 + di * 24
                draw.ellipse([dx - 6, y_cursor + 22, dx + 6, y_cursor + 34], fill=(*dcol, 240))
            hdr_font = _load_font(mono_path, 20)
            draw.text((pad_x + 115, y_cursor + 28), "example.py", font=hdr_font, fill=(*text_muted, 220), anchor="lm")
            for li, cl in enumerate(c_lines):
                txt = cl if len(cl) <= 50 else cl[:47] + "..."
                col = (148, 163, 184, 230) if txt.lstrip().startswith("#") else (226, 232, 240, 250)
                if any(txt.lstrip().startswith(kw) for kw in ("import ", "from ", "def ", "class ", "return ")):
                    col = (56, 189, 248, 255)
                draw.text((pad_x + 28, y_cursor + 64 + li * c_lh), txt, font=c_font, fill=col, anchor="lm")

    # Long-form right-side panel: pick best visual among code, diagram, and math derivation
    if not is_short:
        panel_x1 = int(width * 0.62)
        panel_x2 = width - pad_x
        panel_y1 = top_y + 130
        panel_y2 = height - 190
        has_code = bool(code_snippet)
        has_diag = bool(diagram and diagram.get("nodes"))
        has_math = bool(math_derivation)

        available: list[str] = []
        if has_code:
            available.append("code")
        if has_diag:
            available.append("diagram")
        if has_math:
            available.append("math")

        chosen_panel = ""
        if len(available) == 1:
            chosen_panel = available[0]
        elif available:
            role_key = str(scene.get("role") or "").lower()
            if role_key in ("code", "demo", "implementation", "practice") and has_code:
                chosen_panel = "code"
            elif role_key in ("math", "derivation", "formula", "theory") and has_math:
                chosen_panel = "math"
            elif role_key in ("intuition", "architecture", "workflow", "context", "overview", "hook", "point") and has_diag:
                chosen_panel = "diagram"
            else:
                # Cycle smoothly across available panels so viewers see diagrams, code & derivations
                chosen_panel = available[scene_index % len(available)]

        if chosen_panel == "code":
            draw.rounded_rectangle(
                [panel_x1, panel_y1, panel_x2, panel_y2],
                radius=24,
                fill=(9, 13, 22, 238),
                outline=(*accent1, 165),
                width=2,
            )
            # Editor title bar
            draw.rounded_rectangle([panel_x1, panel_y1, panel_x2, panel_y1 + 58], radius=24, fill=(17, 24, 39, 245))
            draw.rectangle([panel_x1, panel_y1 + 34, panel_x2, panel_y1 + 58], fill=(17, 24, 39, 245))
            for di, dcol in enumerate([(248, 113, 113), (251, 191, 36), (52, 211, 153)]):
                dx = panel_x1 + 32 + di * 26
                draw.ellipse([dx - 7, panel_y1 + 22, dx + 7, panel_y1 + 36], fill=(*dcol, 240))
            hdr_font = _load_font(mono_path, 22)
            draw.text((panel_x1 + 124, panel_y1 + 29), "lesson.py", font=hdr_font, fill=(*text_muted, 230), anchor="lm")

            c_lines = [ln.rstrip() for ln in code_snippet.splitlines()][:13]
            code_font = _load_font(mono_path, 19)
            line_step = 36
            cy = panel_y1 + 92
            for li, cl in enumerate(c_lines):
                if cy > panel_y2 - 36:
                    break
                txt = cl if len(cl) <= 52 else cl[:49] + "..."
                stripped = txt.lstrip()
                col = (148, 163, 184, 230) if stripped.startswith("#") else (226, 232, 240, 250)
                if any(stripped.startswith(kw) for kw in ("import ", "from ", "def ", "class ", "return ", "for ", "if ")):
                    col = (56, 189, 248, 255)
                draw.text((panel_x1 + 26, cy), txt, font=code_font, fill=col, anchor="lm")
                cy += line_step
        elif chosen_panel == "diagram":
            _draw_diagram_panel(
                draw,
                diagram,
                (panel_x1, panel_y1, panel_x2, panel_y2),
                accent1,
                accent2,
                text_primary,
                text_muted,
                font_bold_path,
                font_reg_path,
            )
        elif chosen_panel == "math":
            _draw_derivation_panel(
                draw,
                math_derivation,
                (panel_x1, panel_y1, panel_x2, panel_y2),
                accent1,
                accent2,
                text_primary,
                text_muted,
                font_bold_path,
                mono_path,
            )
        else:
            draw.rounded_rectangle(
                [panel_x1, panel_y1, panel_x2, panel_y2],
                radius=28,
                fill=(15, 23, 42, 175),
                outline=(*accent2, 130),
                width=2,
            )
            # Decorative signal bars / AI node visual
            bar_area_x = panel_x1 + 52
            bar_area_w = (panel_x2 - panel_x1) - 104
            num_bars = 10
            bar_w = max(14, (bar_area_w - (num_bars - 1) * 14) // num_bars)
            base_bar_y = panel_y2 - 120
            for i in range(num_bars):
                val = 0.25 + 0.68 * abs(np.sin((i + 1) * 0.72 + scene_index * 1.1))
                bh = int((panel_y2 - panel_y1 - 270) * val)
                bx = bar_area_x + i * (bar_w + 14)
                color = accent1 if i % 2 == 0 else accent2
                draw.rounded_rectangle([bx, base_bar_y - bh, bx + bar_w, base_bar_y], radius=8, fill=(*color, 210))

            hud_label_font = _load_font(font_bold_path, 24)
            draw.text((panel_x1 + 44, panel_y1 + 38), "AI SIGNAL // LIVE", font=hud_label_font, fill=(*accent1, 220))
            draw.text((panel_x1 + 44, panel_y2 - 74), f"MODULE {scene_index + 1:02d}", font=hud_label_font, fill=(*text_muted, 220))

    # Visual SUBSCRIBE CTA button on the closing / CTA scene
    role = str(scene.get("role") or "").lower()
    if role == "cta" or scene_index == total_scenes - 1:
        sub_font = _load_font(font_bold_path, 38 if is_short else 30)
        sub_label = f"SUBSCRIBE  •  {channel_name.upper()}" if not is_short else "SUBSCRIBE FOR MORE AI"
        sb = draw.textbbox((0, 0), sub_label, font=sub_font)
        sw = (sb[2] - sb[0]) + 110
        sh = (sb[3] - sb[1]) + 42
        if is_short:
            sx1 = (width - sw) // 2
            sy1 = min(max(y_cursor + 24, 980), height - 620)
        else:
            sx1 = pad_x
            sy1 = min(max(y_cursor + 22, 680), height - 200)
        sx2 = sx1 + sw
        sy2 = sy1 + sh
        # Soft red glow behind button
        sub_glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        sgdraw = ImageDraw.Draw(sub_glow)
        sgdraw.rounded_rectangle([sx1 - 6, sy1 - 6, sx2 + 6, sy2 + 6], radius=(sh + 12) // 2, fill=(239, 68, 68, 120))
        sub_glow = sub_glow.filter(ImageFilter.GaussianBlur(radius=14))
        canvas = Image.alpha_composite(canvas, sub_glow)
        draw.rounded_rectangle([sx1, sy1, sx2, sy2], radius=sh // 2, fill=(220, 38, 38, 250), outline=(255, 255, 255, 215), width=3)
        # Play triangle icon
        tri_cx = sx1 + 36
        tri_cy = (sy1 + sy2) // 2
        draw.polygon([(tri_cx - 8, tri_cy - 12), (tri_cx - 8, tri_cy + 12), (tri_cx + 12, tri_cy)], fill=(255, 255, 255, 255))
        draw.text((sx1 + 66, tri_cy), sub_label, font=sub_font, fill=(255, 255, 255, 255), anchor="lm")

    # Bottom progress bar
    bar_h = 12 if is_short else 10
    bar_y = height - (60 if is_short else 32)
    draw.rounded_rectangle([pad_x, bar_y, width - pad_x, bar_y + bar_h], radius=6, fill=(148, 163, 184, 70))
    frac = (scene_index + 1) / max(total_scenes, 1)
    fill_x2 = pad_x + int((width - pad_x * 2) * frac)
    draw.rounded_rectangle([pad_x, bar_y, fill_x2, bar_y + bar_h], radius=6, fill=(*accent1, 255))

    final = Image.alpha_composite(canvas, overlay).convert("RGB")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    final.save(out_path, format="PNG")
    return out_path


def prepare_scene_visual(
    scene: dict[str, Any],
    scene_index: int,
    total_scenes: int,
    width: int,
    height: int,
    cfg: dict[str, Any],
    build_dir: Path,
    video_format: str = "short",
    use_stock: bool = True,
) -> tuple[Path, str]:
    """Return (asset_path, asset_type) where asset_type is 'video' or 'image'."""
    if use_stock and get_env("PEXELS_API_KEY"):
        orientation = "portrait" if video_format == "short" else "landscape"
        stock_path = build_dir / f"scene_{scene_index + 1:02d}_stock.mp4"
        fetched = _fetch_pexels_video(str(scene.get("visual_query", "artificial intelligence")), stock_path, orientation)
        if fetched:
            return fetched, "video"

    slide_path = build_dir / f"scene_{scene_index + 1:02d}_slide.png"
    render_tech_slide(scene, scene_index, total_scenes, width, height, cfg, slide_path, video_format=video_format)
    return slide_path, "image"
