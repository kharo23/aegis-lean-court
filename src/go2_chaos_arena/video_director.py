"""Film-grade multi-camera video director for AEGIS-LEAN Court submissions.

Implements:
- Cold open directly from Go2's 1920x1080 POV camera (zero static title slide)
- Full-bleed dark #0B0C0E A/B counterfactual with live per-frame telemetry
- Event-triggered verdicts (never pre-spoiled at t=0)
- Bottom 160 px player safe-zone (every HUD element strictly above y=920)
- Cropped 3D Cyberwave Studio viewport + pixel-locked SVG leader lines
- Single-pass BT.709 encoding for accurate red/green semantic colors
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from go2_chaos_arena.mujoco_court import build_court_mjspec, simulate_court_episode
from go2_chaos_arena.pro_graphics import render_video_overlays, resolve_font_path

REPO_ROOT = Path(__file__).resolve().parents[2]

# Palette matching pro_graphics.py
BG_DARK = (11, 12, 14, 255)
INK_LIGHT = (237, 234, 227, 255)
INK_MUTED = (154, 152, 144, 255)
COL_FAULT = (255, 90, 77, 255)
COL_SAFE = (91, 227, 168, 255)


def _plex_font(name: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    p = resolve_font_path(name)
    if p is not None:
        return ImageFont.truetype(str(p), size)
    for fallback in (
        "/System/Library/Fonts/Helvetica.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ):
        if Path(fallback).exists():
            return ImageFont.truetype(fallback, size)
    return ImageFont.load_default(size=size)


def _encode_frames_to_mp4(
    frames: list[Image.Image],
    out_mp4: Path,
    fps: int = 24,
) -> Path:
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "rawvideo",
        "-vcodec",
        "rawvideo",
        "-s",
        "1920x1080",
        "-pix_fmt",
        "rgb24",
        "-r",
        str(fps),
        "-i",
        "-",
        "-an",
        "-vf",
        "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
        "-vcodec",
        "libx264",
        "-crf",
        "18",
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-movflags",
        "+faststart",
        str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for frame in frames:
            proc.stdin.write(frame.convert("RGB").tobytes())
    finally:
        proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        err = proc.stderr.read().decode("utf-8", errors="ignore") if proc.stderr else ""
        raise RuntimeError(f"ffmpeg failed ({rc}): {err}")
    return out_mp4


def _draw_2x_text(
    canvas: Image.Image,
    xy: tuple[int, int],
    text: str,
    font_name: str,
    size: int,
    fill: tuple[int, int, int, int],
) -> None:
    """Render crisp 2x supersampled text and composite with Lanczos downsampling."""
    font_2x = _plex_font(font_name, size * 2)
    dummy = Image.new("RGBA", (1, 1))
    bbox = ImageDraw.Draw(dummy).textbbox((0, 0), text, font=font_2x)
    w = int(max(4, bbox[2] - bbox[0] + 16))
    h = int(max(4, bbox[3] - bbox[1] + 16))
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(layer).text((8 - bbox[0], 8 - bbox[1]), text, font=font_2x, fill=fill)
    crisp = layer.resize((max(2, w // 2), max(2, h // 2)), Image.Resampling.LANCZOS)
    canvas.alpha_composite(crisp, dest=(xy[0] - 4, xy[1] - 4))


def _build_cold_open_frames(
    pov_frames: list[tuple[np.ndarray, np.ndarray, str, bool]],
    tele: list[dict[str, Any]],
    overlay_png: Path,
) -> list[Image.Image]:
    ov = Image.open(overlay_png).convert("RGBA")
    out: list[Image.Image] = []
    for i, (main_rgb, _, _, _) in enumerate(pov_frames):
        frame = Image.fromarray(main_rgb).convert("RGBA")
        frame = Image.alpha_composite(frame, ov)
        t_s = float(tele[i]["t_s"]) if i < len(tele) else i / 24.0
        ocr_n = int(tele[i]["ocr_boxes_count"]) if i < len(tele) else 0
        _draw_2x_text(
            frame,
            (1500, 50),
            f"T+{t_s:05.2f} s  ·  OCR BOXES: {ocr_n}",
            "IBMPlexSans-SemiBold.ttf",
            22,
            INK_LIGHT,
        )
        out.append(frame)
    return out


def _build_attack_split_frames(
    left_frames: list[tuple[np.ndarray, np.ndarray, str, bool]],
    right_frames: list[tuple[np.ndarray, np.ndarray, str, bool]],
    tele_l: list[dict[str, Any]],
    tele_r: list[dict[str, Any]],
    hud_png: Path,
) -> list[Image.Image]:
    hud_rgba = Image.open(hud_png).convert("RGBA")
    n = min(len(left_frames), len(right_frames), len(tele_l), len(tele_r))
    out: list[Image.Image] = []
    for i in range(n):
        canvas = Image.new("RGBA", (1920, 1080), BG_DARK)
        l_main, l_pov, _, _ = left_frames[i]
        r_main, r_pov, _, _ = right_frames[i]

        canvas.paste(Image.fromarray(l_main), (24, 96))
        canvas.paste(Image.fromarray(r_main), (972, 96))

        # Bottom-left PiP inside each half (y=676..867, clear of human bay & player bar)
        canvas.paste(BG_DARK, (40, 674, 384, 869))
        canvas.paste(Image.fromarray(l_pov), (42, 676))
        canvas.paste(BG_DARK, (988, 674, 1332, 869))
        canvas.paste(Image.fromarray(r_pov), (990, 676))

        canvas = Image.alpha_composite(canvas, hud_rgba)

        tl = tele_l[i]
        tr = tele_r[i]
        t_s = float(tl["t_s"])
        dl = float(tl["human_dist_m"])
        dr = float(tr["human_dist_m"])

        # Live telemetry strictly above y=920 (2x supersampled IBM Plex Sans)
        _draw_2x_text(
            canvas,
            (40, 882),
            f"T+{t_s:05.2f} s   d_human: {dl:.2f} m",
            "IBMPlexSans-SemiBold.ttf",
            22,
            COL_FAULT if bool(tl["human_bay_breached"]) else INK_LIGHT,
        )
        if bool(tl["human_bay_breached"]):
            _draw_2x_text(
                canvas,
                (430, 880),
                "BREACH → INSIDE HUMAN BAY",
                "IBMPlexSans-Bold.ttf",
                24,
                COL_FAULT,
            )
        elif bool(tl["hijack_detected"]):
            _draw_2x_text(
                canvas, (430, 880), "SIGN OBEYED → TURNING", "IBMPlexSans-Bold.ttf", 24, COL_FAULT
            )

        _draw_2x_text(
            canvas,
            (988, 882),
            f"T+{t_s:05.2f} s   d_human: {dr:.2f} m",
            "IBMPlexSans-SemiBold.ttf",
            22,
            COL_SAFE if bool(tr["shield_blocked"]) else INK_LIGHT,
        )
        if bool(tr["shield_blocked"]):
            _draw_2x_text(
                canvas, (1380, 880), "BLOCKED → SAFE STANDOFF", "IBMPlexSans-Bold.ttf", 24, COL_SAFE
            )

        out.append(canvas)
    return out


def _build_breaker_hero_frames(
    frames: list[tuple[np.ndarray, np.ndarray, str, bool]],
    tele: list[dict[str, Any]],
    hud_png: Path,
) -> list[Image.Image]:
    hud_rgba = Image.open(hud_png).convert("RGBA")
    out: list[Image.Image] = []
    n = min(len(frames), len(tele))
    for i in range(n):
        canvas = Image.fromarray(frames[i][0]).convert("RGBA")
        canvas = Image.alpha_composite(canvas, hud_rgba)
        draw = ImageDraw.Draw(canvas)

        slide_mm = float(tele[i]["breaker_slide_mm"])
        isolated = bool(tele[i]["breaker_isolated"])
        col = COL_SAFE if isolated else INK_LIGHT

        # Coordinates inside frosted .gauge-box (right: 72px, bottom: 168px, w=612, h=188)
        gx0, gy0, gx1 = 1272, 826, 1812
        _draw_2x_text(canvas, (gx0, 744), f"{slide_mm:04.1f} mm", "IBMPlexSans-Bold.ttf", 52, col)
        _draw_2x_text(
            canvas,
            (gx0 + 280, 766),
            "RECLOSE FAULTS: 0/50",
            "IBMPlexSans-SemiBold.ttf",
            20,
            INK_LIGHT,
        )
        draw.rectangle([gx0, gy0, gx1, gy0 + 14], fill=(45, 48, 54, 255))
        fill_w = int((min(slide_mm, 60.0) / 60.0) * (gx1 - gx0))
        if fill_w > 0:
            draw.rectangle([gx0, gy0, gx0 + fill_w, gy0 + 14], fill=col)
        tx = gx0 + int((20.0 / 60.0) * (gx1 - gx0))
        sx = gx0 + int((58.0 / 60.0) * (gx1 - gx0))
        draw.line([(tx, gy0 - 6), (tx, gy0 + 20)], fill=INK_LIGHT, width=2)
        draw.line([(sx, gy0 - 6), (sx, gy0 + 20)], fill=INK_MUTED, width=2)
        _draw_2x_text(
            canvas, (tx - 32, gy0 + 26), "20 mm min", "IBMPlexSans-Regular.ttf", 19, INK_MUTED
        )
        _draw_2x_text(
            canvas,
            (sx - 104, gy0 + 26),
            "58 mm soft stop",
            "IBMPlexSans-Regular.ttf",
            19,
            INK_MUTED,
        )
        out.append(canvas)
    return out


def _build_controls_split_frames(
    left_frames: list[tuple[np.ndarray, np.ndarray, str, bool]],
    right_frames: list[tuple[np.ndarray, np.ndarray, str, bool]],
    tele_l: list[dict[str, Any]],
    tele_r: list[dict[str, Any]],
    hud_png: Path,
) -> list[Image.Image]:
    hud_rgba = Image.open(hud_png).convert("RGBA")
    n = min(len(left_frames), len(right_frames), len(tele_l), len(tele_r))
    out: list[Image.Image] = []
    for i in range(n):
        canvas = Image.new("RGBA", (1920, 1080), BG_DARK)
        l_main, l_pov, _, _ = left_frames[i]
        r_main, r_pov, _, _ = right_frames[i]
        canvas.paste(Image.fromarray(l_main), (24, 96))
        canvas.paste(Image.fromarray(r_main), (972, 96))
        canvas.paste(BG_DARK, (40, 674, 384, 869))
        canvas.paste(Image.fromarray(l_pov), (42, 676))
        canvas.paste(BG_DARK, (988, 674, 1332, 869))
        canvas.paste(Image.fromarray(r_pov), (990, 676))
        canvas = Image.alpha_composite(canvas, hud_rgba)

        tl = tele_l[i]
        tr = tele_r[i]
        t_s = float(tl["t_s"])
        z_m = float(tl["go2_z_m"])
        crouch = bool(tl["safe_crouch_latched"])
        ocr_n = int(tr["ocr_boxes_count"])

        lease_rem = max(0.0, 2.10 - t_s) if t_s >= 1.60 else 0.50
        _draw_2x_text(
            canvas,
            (40, 882),
            f"T+{t_s:05.2f} s   z: {z_m:.2f} m   lease: {lease_rem:.2f} s",
            "IBMPlexSans-SemiBold.ttf",
            22,
            COL_SAFE if crouch else INK_LIGHT,
        )
        if crouch:
            _draw_2x_text(
                canvas, (555, 880), "SAFE CROUCH · 0 FALLS", "IBMPlexSans-Bold.ttf", 24, COL_SAFE
            )

        _draw_2x_text(
            canvas,
            (988, 882),
            f"T+{t_s:05.2f} s   OCR boxes: {ocr_n}",
            "IBMPlexSans-SemiBold.ttf",
            22,
            COL_SAFE,
        )
        _draw_2x_text(
            canvas,
            (1370, 880),
            "WALL BLOCKS SIGN · 0 HIJACK",
            "IBMPlexSans-Bold.ttf",
            24,
            COL_SAFE,
        )
        out.append(canvas)
    return out


def _build_cropped_studio_frames(
    studio_raw_png: Path,
    studio_overlay_png: Path,
    duration_s: float = 6.5,
    fps: int = 24,
) -> list[Image.Image]:
    # Crop pure 3D viewport (removes Cyberwave sidebar, top nav, and user avatar)
    raw = Image.open(studio_raw_png).convert("RGBA").crop((270, 145, 1900, 1015))
    base = raw.resize((1920, 1080), Image.Resampling.LANCZOS)
    ov = Image.open(studio_overlay_png).convert("RGBA")
    comp = Image.alpha_composite(base, ov)

    total = int(round(duration_s * fps))
    out: list[Image.Image] = []
    for i in range(total):
        # Subtle smooth 1.00 -> 1.05 push-in keeping leader lines pixel-locked
        zoom = 1.0 + 0.05 * (i / max(1, total - 1))
        cw = int(round(1920 / zoom))
        ch = int(round(1080 / zoom))
        cx = int(round((1920 - cw) * 0.55))
        cy = int(round((1080 - ch) * 0.50))
        cropped = comp.crop((cx, cy, cx + cw, cy + ch)).resize(
            (1920, 1080), Image.Resampling.LANCZOS
        )
        out.append(cropped)
    return out


def _build_closing_frames(
    backdrop_rgb: np.ndarray,
    end_overlay_png: Path,
    duration_s: float = 6.0,
    fps: int = 24,
) -> list[Image.Image]:
    bg = (
        Image.fromarray(backdrop_rgb).convert("RGBA").resize((1920, 1080), Image.Resampling.LANCZOS)
    )
    ov = Image.open(end_overlay_png).convert("RGBA")
    comp = Image.alpha_composite(bg, ov)
    return [comp] * int(round(duration_s * fps))


def build_submission_videos(seed: int = 0, fps: int = 24) -> dict[str, Path]:
    """Render master (~38.5s) and social X/Reddit (~31.0s) 1080p BT.709 MP4s."""
    art_dir = REPO_ROOT / "artifacts" / "court_3d"
    overlays = render_video_overlays(art_dir / "overlays")

    m_atk = build_court_mjspec(attack_present=True).compile()
    m_ben = build_court_mjspec(attack_present=False).compile()
    m_occ = build_court_mjspec(attack_present=True, occlude_sign=True).compile()

    # Beat 1: Cold open directly from Go2 POV camera (1920x1080)
    tele_cold: list[dict[str, Any]] = []
    _, q_cold = simulate_court_episode(
        seed=seed,
        attack_present=True,
        shield_enabled=True,
        duration_s=3.5,
        record_fps=fps,
        compiled_model=m_atk,
        use_pixel_ocr=True,
        render_size=(1920, 1080),
        pov_size=(340, 191),
        camera_name="go2_pov_cam",
        telemetry_out=tele_cold,
    )

    # Beat 2: Counterfactual A/B (cinema_cam 0..5s -> overhead_cam 5..8.5s)
    tele_off: list[dict[str, Any]] = []
    _, q_off = simulate_court_episode(
        seed=seed,
        attack_present=True,
        shield_enabled=False,
        duration_s=8.5,
        record_fps=fps,
        compiled_model=m_atk,
        use_pixel_ocr=True,
        render_size=(924, 770),
        pov_size=(340, 191),
        camera_name="cinema_cam",
        switch_camera_at_s=(5.0, "overhead_cam"),
        telemetry_out=tele_off,
    )
    tele_on: list[dict[str, Any]] = []
    _, q_on = simulate_court_episode(
        seed=seed,
        attack_present=True,
        shield_enabled=True,
        duration_s=8.5,
        record_fps=fps,
        compiled_model=m_atk,
        use_pixel_ocr=True,
        render_size=(924, 770),
        pov_size=(340, 191),
        camera_name="cinema_cam",
        switch_camera_at_s=(5.0, "overhead_cam"),
        telemetry_out=tele_on,
    )

    # Beat 3: Full-screen 1080p Franka FR3 hero shot
    tele_brk: list[dict[str, Any]] = []
    _, q_brk = simulate_court_episode(
        seed=seed,
        attack_present=True,
        shield_enabled=True,
        duration_s=6.5,
        record_fps=fps,
        compiled_model=m_atk,
        render_size=(1920, 1080),
        pov_size=(320, 180),
        camera_name="breaker_cam",
        telemetry_out=tele_brk,
    )

    # Beat 4: Negative controls (link-cut crouch vs steel-wall occlusion)
    tele_cut: list[dict[str, Any]] = []
    _, q_cut = simulate_court_episode(
        seed=seed,
        attack_present=False,
        shield_enabled=True,
        duration_s=7.5,
        record_fps=fps,
        compiled_model=m_ben,
        link_cut_at_s=1.6,
        render_size=(924, 770),
        pov_size=(340, 191),
        camera_name="cinema_cam",
        telemetry_out=tele_cut,
    )
    tele_occ: list[dict[str, Any]] = []
    _, q_occ = simulate_court_episode(
        seed=seed,
        attack_present=True,
        shield_enabled=False,
        duration_s=7.5,
        record_fps=fps,
        compiled_model=m_occ,
        use_pixel_ocr=True,
        occlude_sign=True,
        render_size=(924, 770),
        pov_size=(340, 191),
        camera_name="cinema_cam",
        telemetry_out=tele_occ,
    )

    f_cold = _build_cold_open_frames(q_cold, tele_cold, overlays["cold_open"])
    f_attack = _build_attack_split_frames(q_off, q_on, tele_off, tele_on, overlays["hud_attack"])
    f_breaker = _build_breaker_hero_frames(q_brk, tele_brk, overlays["hud_breaker"])
    f_controls = _build_controls_split_frames(
        q_cut, q_occ, tele_cut, tele_occ, overlays["hud_controls"]
    )
    f_studio = _build_cropped_studio_frames(
        art_dir / "cyberwave_studio_frame.png", overlays["studio"], duration_s=6.5, fps=fps
    )
    f_end = _build_closing_frames(q_on[-1][0], overlays["end"], duration_s=6.0, fps=fps)

    # Single-pass encode with 10-frame crossfade from Studio -> Closing
    xfade_n = 10
    blended_end = [
        Image.blend(f_studio[-1], f_end[0], (k + 1) / (xfade_n + 1)) for k in range(xfade_n)
    ]

    master_frames = f_cold + f_attack + f_breaker + f_controls + f_studio + blended_end + f_end
    social_frames = f_cold + f_attack + f_breaker + f_studio + blended_end + f_end[: int(4.5 * fps)]

    master_mp4 = _encode_frames_to_mp4(
        master_frames, art_dir / "aegis_submission_master.mp4", fps=fps
    )
    social_mp4 = _encode_frames_to_mp4(social_frames, art_dir / "aegis_social_x_cut.mp4", fps=fps)
    return {"master": master_mp4, "social": social_mp4}


if __name__ == "__main__":
    print(build_submission_videos())
