"""
Projector renderer: Full-screen Pygame window for the projector display.
Renders background image, terrain, grid, freehand drawing strokes, miniatures, and effects.
"""
import io
import math
import os
import threading
import time
from typing import Optional

try:
    import pygame
except ImportError:
    pygame = None

try:
    from PIL import Image as PILImage
except ImportError:
    PILImage = None

from config.settings import (
    CELL_HEIGHT_MM,
    CELL_WIDTH_MM,
    GRID_COLS,
    GRID_ROWS,
    MEDIA_DIR,
    MINIATURE_REGISTRY,
    PROJECTOR_FULLSCREEN,
    PROJECTOR_HEIGHT,
    PROJECTOR_WIDTH,
    TABLE_HEIGHT_MM,
    TABLE_WIDTH_MM,
    TERRAIN_COLORS,
    TerrainType,
)
from core.coordinates import CoordinateTransformer
from core.state_bus import StateBus
from renderer.effects import EffectManager


class _GifAnimation:
    """Holds frames + durations for an animated image (GIF or static)."""
    def __init__(self):
        self.frames: list = []
        self.durations: list = []
        self.frame_idx: int = 0
        self.last_update: float = 0.0
        self.is_animated: bool = False

    def get_current_frame(self) -> object:
        if not self.frames:
            return None
        now = time.time()
        if self.is_animated and len(self.frames) > 1:
            elapsed = now - self.last_update
            if elapsed >= self.durations[self.frame_idx] / 1000.0:
                self.frame_idx = (self.frame_idx + 1) % len(self.frames)
                self.last_update = now
        return self.frames[self.frame_idx]


class ProjectorRenderer:

    def __init__(self, state_bus: StateBus, transformer: CoordinateTransformer):
        self.state_bus = state_bus
        self.transformer = transformer
        self.effect_manager = EffectManager(transformer)

        self._thread: Optional[threading.Thread] = None
        self._running = False

        self.screen_width = PROJECTOR_WIDTH
        self.screen_height = PROJECTOR_HEIGHT
        self.scale_x = self.screen_width / TABLE_WIDTH_MM
        self.scale_y = self.screen_height / TABLE_HEIGHT_MM

        self.surface: Optional[pygame.Surface] = None
        self.clock: Optional[pygame.Clock] = None

        self._bg_surface: Optional[pygame.Surface] = None
        self._bg_data: Optional[bytes] = None
        self._media_cache: dict[str, _GifAnimation] = {}

    def start(self):
        self._running = True
        self._thread = threading.Thread(target=self._render_loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=3.0)
        pygame.quit()

    def _render_loop(self):
        pygame.init()

        if PROJECTOR_FULLSCREEN:
            self.surface = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
        else:
            self.surface = pygame.display.set_mode(
                (self.screen_width, self.screen_height), pygame.RESIZABLE
            )

        pygame.display.set_caption("Aksarium Table Projector")
        self.clock = pygame.time.Clock()

        while self._running and self.state_bus.running:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    self._running = False
                if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                    self._running = False

            self.surface.fill((10, 10, 15))

            self._update_background()
            self._draw_background()
            self._draw_placed_images(projector_only=True)
            self._draw_terrain()
            self._draw_grid()
            self._draw_strokes()
            self._draw_miniatures()
            self._draw_effects()
            self._draw_auras()
            self._draw_fog_of_war()

            pygame.display.flip()
            self.clock.tick(60)

    def _mm_to_screen(self, x_mm: float, y_mm: float) -> tuple[int, int]:
        return int(x_mm * self.scale_x), int(y_mm * self.scale_y)

    def _update_background(self):
        bg_data = self.state_bus.get_background_image()
        if bg_data is not None and bg_data != self._bg_data:
            self._bg_data = bg_data
            try:
                bio = io.BytesIO(bg_data)
                img = pygame.image.load(bio)
                self._bg_surface = pygame.transform.scale(
                    img, (self.screen_width, self.screen_height)
                )
            except Exception as e:
                print(f"[Renderer] Background load error: {e}")
                self._bg_surface = None
        elif bg_data is None:
            self._bg_surface = None
            self._bg_data = None

    def _draw_background(self):
        if self._bg_surface:
            self.surface.blit(self._bg_surface, (0, 0))

    def _draw_terrain(self):
        if self._bg_surface:
            return

        with self.state_bus._lock:
            terrain = [row[:] for row in self.state_bus.terrain_grid]

        cell_w_px = int(CELL_WIDTH_MM * self.scale_x)
        cell_h_px = int(CELL_HEIGHT_MM * self.scale_y)

        for col in range(GRID_COLS):
            for row in range(GRID_ROWS):
                t = terrain[col][row]
                if t == TerrainType.NORMAL:
                    continue
                color = TERRAIN_COLORS.get(t, (20, 20, 30))
                x_px = int(col * CELL_WIDTH_MM * self.scale_x)
                y_px = int(row * CELL_HEIGHT_MM * self.scale_y)
                rect = pygame.Rect(x_px, y_px, cell_w_px, cell_h_px)
                pygame.draw.rect(self.surface, color, rect)

                if t == TerrainType.WALL:
                    pygame.draw.rect(self.surface, (140, 140, 140), rect, 2)
                elif t == TerrainType.WATER:
                    wave = int(3 * math.sin(time.time() * 2 + col + row))
                    for wy in range(y_px + 8, y_px + cell_h_px - 4, 12):
                        pygame.draw.line(self.surface, (40, 70, 160),
                                         (x_px + 4, wy + wave),
                                         (x_px + cell_w_px - 4, wy - wave), 1)
                elif t == TerrainType.LAVA:
                    pulse = int(30 * (0.5 + 0.5 * math.sin(time.time() * 3 + col * row)))
                    inner = rect.inflate(-8, -8)
                    pygame.draw.rect(self.surface, (min(255, 160 + pulse), 40, 10), inner)

    def _draw_grid(self):
        grid_color = (60, 60, 70) if self._bg_surface else (40, 40, 50)
        line_w = 2 if self._bg_surface else 1

        for col in range(GRID_COLS + 1):
            x_px = int(col * CELL_WIDTH_MM * self.scale_x)
            pygame.draw.line(self.surface, grid_color, (x_px, 0), (x_px, self.screen_height), line_w)

        for row in range(GRID_ROWS + 1):
            y_px = int(row * CELL_HEIGHT_MM * self.scale_y)
            pygame.draw.line(self.surface, grid_color, (0, y_px), (self.screen_width, y_px), line_w)

        pygame.draw.rect(self.surface, (80, 80, 100), (0, 0, self.screen_width, self.screen_height), 3)

    _FADE_BANDS = 16
    _DASH_MULT = 6.0
    _GAP_MULT = 4.0
    _DOT_MULT = 2.0
    _HATCH_GAP_MULT = 2.5
    _HATCH_HALF_MULT = 1.5

    def _draw_strokes(self):
        strokes = self.state_bus.get_active_strokes()

        for stroke in strokes:
            if len(stroke.points) < 2:
                continue

            if stroke.is_eraser:
                self._draw_eraser_stroke(stroke)
                continue

            color = pygame.Color(stroke.color)
            stroke_surf = pygame.Surface((self.screen_width, self.screen_height), pygame.SRCALPHA)
            width = max(1, int(stroke.width * min(self.scale_x, self.scale_y) * 0.3))

            pts = [
                (int(p[0] * self.screen_width), int(p[1] * self.screen_height),
                 p[2] if len(p) > 2 else 0.0)
                for p in stroke.points
            ]

            has_fade = stroke.fade_duration > 0

            if stroke.pattern == "solid":
                self._draw_solid_banded(stroke_surf, stroke, pts, color, width, has_fade)
            elif stroke.pattern == "dashed":
                self._draw_dashed(stroke_surf, stroke, pts, color, width, has_fade)
            elif stroke.pattern == "dotted":
                self._draw_dotted(stroke_surf, stroke, pts, color, width, has_fade)
            elif stroke.pattern == "crosshatch":
                self._draw_crosshatch(stroke_surf, stroke, pts, color, width, has_fade)

            self.surface.blit(stroke_surf, (0, 0))

    def _draw_eraser_stroke(self, stroke):
        stroke_surf = pygame.Surface((self.screen_width, self.screen_height), pygame.SRCALPHA)
        width = max(1, int(stroke.width * min(self.scale_x, self.scale_y) * 0.3))
        for i in range(len(stroke.points) - 1):
            p1 = (int(stroke.points[i][0] * self.screen_width), int(stroke.points[i][1] * self.screen_height))
            p2 = (int(stroke.points[i + 1][0] * self.screen_width), int(stroke.points[i + 1][1] * self.screen_height))
            pygame.draw.line(stroke_surf, (0, 0, 0, 0), p1, p2, width * 3)
        self.surface.blit(stroke_surf, (0, 0))

    def _stroke_alpha(self, stroke, t: float, has_fade: bool) -> int:
        if not has_fade:
            return 255
        frac = min(1.0, stroke.point_age(t) / stroke.fade_duration)
        return int(255 * (1.0 - frac))

    def _stroke_band(self, stroke, t: float, has_fade: bool) -> int:
        if not has_fade:
            return 0
        frac = min(1.0, stroke.point_age(t) / stroke.fade_duration)
        return min(self._FADE_BANDS - 1, int((1.0 - frac) * self._FADE_BANDS))

    def _draw_solid_banded(self, surf, stroke, pts, color, width, has_fade):
        n = len(pts)
        c0 = (color.r, color.g, color.b)
        cap_r = max(1, width // 2)

        if not has_fade:
            pts_xy = [(p[0], p[1]) for p in pts]
            pygame.draw.lines(surf, c0 + (255,), False, pts_xy, width)
            pygame.draw.circle(surf, c0 + (255,), pts_xy[0], cap_r)
            pygame.draw.circle(surf, c0 + (255,), pts_xy[-1], cap_r)
            return

        start = 0
        cur_band = self._stroke_band(stroke, pts[0][2], True)
        for i in range(1, n + 1):
            band = self._stroke_band(stroke, pts[i][2], True) if i < n else -1
            if band == cur_band:
                continue
            if i - start >= 2:
                alpha = self._stroke_alpha(stroke, pts[start][2], True)
                if alpha > 0:
                    c = c0 + (alpha,)
                    band_pts = [(pts[j][0], pts[j][1]) for j in range(start, i)]
                    pygame.draw.lines(surf, c, False, band_pts, width)
                    pygame.draw.circle(surf, c, band_pts[0], cap_r)
                    pygame.draw.circle(surf, c, band_pts[-1], cap_r)
            start = i
            cur_band = band

    def _stroke_arc(self, stroke, pts) -> list:
        key = (len(pts), stroke.pattern, stroke.width)
        if getattr(stroke, "_arc_key", None) == key:
            return stroke._arc_cum
        cum = [0.0]
        for i in range(1, len(pts)):
            dx = pts[i][0] - pts[i - 1][0]
            dy = pts[i][1] - pts[i - 1][1]
            cum.append(cum[-1] + math.hypot(dx, dy))
        stroke._arc_key = key
        stroke._arc_cum = cum
        return cum

    @staticmethod
    def _lerp_pt(a, b, f):
        return (a[0] + f * (b[0] - a[0]),
                a[1] + f * (b[1] - a[1]),
                a[2] + f * (b[2] - a[2]))

    def _subpolyline(self, pts, cum, lo, hi):
        out = []
        n = len(pts)
        i = 0
        while i < n and cum[i] < lo:
            i += 1
        if i == 0:
            out.append(pts[0])
        elif i >= n:
            return out
        else:
            seg_len = cum[i] - cum[i - 1]
            f = (lo - cum[i - 1]) / seg_len if seg_len > 0 else 0.0
            out.append(self._lerp_pt(pts[i - 1], pts[i], f))
        while i < n and cum[i] < hi:
            out.append(pts[i])
            i += 1
        if i >= n:
            out.append(pts[-1])
            return out
        if cum[i - 1] <= hi:
            seg_len = cum[i] - cum[i - 1]
            f = (hi - cum[i - 1]) / seg_len if seg_len > 0 else 0.0
            out.append(self._lerp_pt(pts[i - 1], pts[i], f))
        return out

    def _point_at(self, pts, cum, dist):
        n = len(pts)
        i = 0
        while i + 1 < n and cum[i + 1] < dist:
            i += 1
        if i + 1 >= n:
            return pts[-1], n - 2
        seg_len = cum[i + 1] - cum[i]
        f = (dist - cum[i]) / seg_len if seg_len > 0 else 0.0
        return self._lerp_pt(pts[i], pts[i + 1], f), i

    def _draw_dashed(self, surf, stroke, pts, color, width, has_fade):
        if len(pts) < 2:
            return
        cum = self._stroke_arc(stroke, pts)
        total = cum[-1]
        if total <= 0:
            return
        dash_len = self._DASH_MULT * width
        gap_len = self._GAP_MULT * width
        cap_r = max(1, width // 2)
        c0 = (color.r, color.g, color.b)
        pos = 0.0
        while pos < total:
            end = min(pos + dash_len, total)
            seg = self._subpolyline(pts, cum, pos, end)
            pos = end + gap_len
            if len(seg) < 2:
                continue
            alpha = self._stroke_alpha(stroke, seg[0][2], has_fade)
            if alpha <= 0:
                continue
            c = c0 + (alpha,)
            seg_xy = [(p[0], p[1]) for p in seg]
            pygame.draw.lines(surf, c, False, seg_xy, width)
            pygame.draw.circle(surf, c, seg_xy[0], cap_r)
            pygame.draw.circle(surf, c, seg_xy[-1], cap_r)

    def _draw_dotted(self, surf, stroke, pts, color, width, has_fade):
        if len(pts) < 2:
            return
        cum = self._stroke_arc(stroke, pts)
        total = cum[-1]
        if total <= 0:
            return
        gap = self._DOT_MULT * width
        radius = max(1, width // 2)
        c0 = (color.r, color.g, color.b)
        pos = 0.0
        while pos < total:
            p, _ = self._point_at(pts, cum, pos)
            alpha = self._stroke_alpha(stroke, p[2], has_fade)
            if alpha > 0:
                pygame.draw.circle(surf, c0 + (alpha,), (int(p[0]), int(p[1])), radius)
            pos += gap

    def _draw_crosshatch(self, surf, stroke, pts, color, width, has_fade):
        if len(pts) < 2:
            return
        cum = self._stroke_arc(stroke, pts)
        total = cum[-1]
        if total <= 0:
            return
        gap = self._HATCH_GAP_MULT * width
        half = self._HATCH_HALF_MULT * width
        tick_w = max(1, width // 2)
        c0 = (color.r, color.g, color.b)
        pos = 0.0
        flip = False
        n = len(pts)
        while pos < total:
            p, i = self._point_at(pts, cum, pos)
            dx = pts[i + 1][0] - pts[i][0] if i + 1 < n else 0.0
            dy = pts[i + 1][1] - pts[i][1] if i + 1 < n else 0.0
            tilt = math.atan2(dy, dx) + (math.pi / 4 if flip else -math.pi / 4)
            flip = not flip
            c = math.cos(tilt) * half
            s = math.sin(tilt) * half
            alpha = self._stroke_alpha(stroke, p[2], has_fade)
            if alpha > 0:
                col = c0 + (alpha,)
                p1 = (int(p[0] - c), int(p[1] - s))
                p2 = (int(p[0] + c), int(p[1] + s))
                pygame.draw.line(surf, col, p1, p2, tick_w)
                cap_r = max(1, tick_w // 2)
                pygame.draw.circle(surf, col, p1, cap_r)
                pygame.draw.circle(surf, col, p2, cap_r)
            pos += gap

    def _draw_miniatures(self):
        minis = self.state_bus.get_all_miniatures()
        characters = self.state_bus.get_all_characters()

        for mid, m in minis.items():
            char_sheet = characters.get(mid)
            profile = MINIATURE_REGISTRY.get(mid)

            if char_sheet:
                color = char_sheet.color
                name = char_sheet.name
                hp_text = f"{char_sheet.hp}/{char_sheet.max_hp}"
            elif profile:
                color = profile.color
                name = profile.name
                hp_text = None
            else:
                color = (200, 200, 200)
                name = f"ID{mid}"
                hp_text = None

            px, py = self._mm_to_screen(m.x_mm, m.y_mm)
            radius = int(15 * min(self.scale_x, self.scale_y))

            pygame.draw.circle(self.surface, color, (px, py), radius, 3)
            pygame.draw.circle(self.surface, color, (px, py), 4)

            theta_rad = math.radians(m.theta_deg)
            arrow_len = radius + 10
            ax = px + int(arrow_len * math.cos(theta_rad))
            ay = py + int(arrow_len * math.sin(theta_rad))
            pygame.draw.line(self.surface, color, (px, py), (ax, ay), 2)

            font = pygame.font.SysFont("consolas", 14)

            bg_rect = font.size(name)
            bg_surf = pygame.Surface((bg_rect[0] + 6, bg_rect[1] + 2), pygame.SRCALPHA)
            bg_surf.fill((0, 0, 0, 160))
            self.surface.blit(bg_surf, (px - bg_rect[0] // 2 - 3, py - radius - 34))

            text = font.render(name, True, color)
            text_rect = text.get_rect(center=(px, py - radius - 24))
            self.surface.blit(text, text_rect)

            if hp_text:
                hp_pct = char_sheet.hp / char_sheet.max_hp if char_sheet else 1
                hp_color = (100, 255, 100) if hp_pct > 0.5 else (
                    (255, 180, 50) if hp_pct > 0.25 else (255, 60, 60)
                )
                hp_surf = font.render(hp_text, True, hp_color)
                hp_rect = hp_surf.get_rect(center=(px, py - radius - 10))
                self.surface.blit(hp_surf, hp_rect)

    def _draw_effects(self):
        effects = self.state_bus.get_active_effects()
        for effect in effects:
            self.effect_manager.render_effect(self.surface, effect, self._mm_to_screen)

    def _draw_auras(self):
        """Draw persistent glowing buff/debuff rings locked to miniatures."""
        auras = self.state_bus.get_auras()
        if not auras:
            return
        minis = self.state_bus.get_all_miniatures()
        characters = self.state_bus.get_all_characters()
        now = time.time()
        scale = min(self.scale_x, self.scale_y)
        pulse = 0.5 + 0.5 * math.sin(now * 2.2)

        glow = pygame.Surface((self.screen_width, self.screen_height), pygame.SRCALPHA)
        for aura in auras:
            m = minis.get(aura.mini_id)
            if m is None:
                continue
            char_sheet = characters.get(aura.mini_id)
            if char_sheet:
                size_mm = char_sheet.size_cells * CELL_WIDTH_MM
            else:
                profile = MINIATURE_REGISTRY.get(aura.mini_id)
                size_mm = profile.size_mm if profile else CELL_WIDTH_MM
            color = aura.color
            if len(color) >= 3:
                color = (int(color[0]), int(color[1]), int(color[2]))
            px, py = self._mm_to_screen(m.x_mm, m.y_mm)
            radius = max(6, int(size_mm * aura.radius_mult * scale))

            base_alpha = int(70 + 30 * pulse)
            ring_alpha = int(160 + 60 * pulse)
            pygame.draw.circle(glow, (*color, base_alpha), (px, py), radius)
            pygame.draw.circle(glow, (*color, ring_alpha), (px, py), radius, 3)
            pygame.draw.circle(glow, (*color, base_alpha), (px, py), max(1, int(radius * 0.8)), 1)

        self.surface.blit(glow, (0, 0))

    def _load_media_image(self, filename: str) -> Optional[_GifAnimation]:
        if filename in self._media_cache:
            return self._media_cache[filename]
        filepath = os.path.join(MEDIA_DIR, filename)
        if not os.path.exists(filepath):
            return None
        anim = _GifAnimation()
        try:
            if PILImage is not None:
                pil_img = PILImage.open(filepath)
                if getattr(pil_img, 'is_animated', False) and pil_img.n_frames > 1:
                    anim.is_animated = True
                    last_frame = None
                    for i in range(pil_img.n_frames):
                        pil_img.seek(i)
                        frame = pil_img.convert('RGBA')
                        if last_frame is not None:
                            frame = PILImage.alpha_composite(last_frame.copy(), frame)
                        last_frame = frame.copy()
                        duration = pil_img.info.get('duration', 100)
                        raw = frame.tobytes()
                        size = frame.size
                        mode = frame.mode
                        if mode == 'RGBA':
                            surf = pygame.image.frombuffer(raw, size, 'RGBA')
                        else:
                            surf = pygame.image.frombuffer(raw, size, 'RGB')
                        surf = surf.convert_alpha()
                        anim.frames.append(surf)
                        anim.durations.append(max(20, duration))
                    anim.frame_idx = 0
                else:
                    frame = pil_img.convert('RGBA')
                    raw = frame.tobytes()
                    surf = pygame.image.frombuffer(raw, frame.size, 'RGBA')
                    surf = surf.convert_alpha()
                    anim.frames = [surf]
                    anim.durations = [0]
            else:
                surf = pygame.image.load(filepath)
                surf = surf.convert_alpha()
                anim.frames = [surf]
                anim.durations = [0]
            self._media_cache[filename] = anim
            return anim
        except Exception:
            return None

    def _draw_placed_images(self, projector_only: bool = False):
        images = self.state_bus.get_placed_images()
        for img in images:
            if projector_only and not img.is_visible:
                continue
            anim = self._load_media_image(img.filename)
            if anim is None:
                continue
            surf = anim.get_current_frame()
            if surf is None:
                continue
            effective_w = img.width_norm * img.scale
            effective_h = img.height_norm * img.scale
            w_px = int(effective_w * self.screen_width)
            h_px = int(effective_h * self.screen_height)
            if w_px <= 0 or h_px <= 0:
                continue
            try:
                scaled = pygame.transform.scale(surf, (w_px, h_px))
                if abs(img.rotation_deg) > 1:
                    scaled = pygame.transform.rotate(scaled, -img.rotation_deg)
                if img.opacity < 1.0:
                    scaled.set_alpha(int(255 * img.opacity))
                x_px = int(img.x_norm * self.screen_width) - w_px // 2
                y_px = int(img.y_norm * self.screen_height) - h_px // 2
                rect = scaled.get_rect(center=(x_px + w_px // 2, y_px + h_px // 2))
                self.surface.blit(scaled, rect)
            except Exception:
                pass

    def _draw_fog_of_war(self):
        vr = self.state_bus.get_visible_region()
        if vr is None:
            return
        col_w = self.screen_width / GRID_COLS
        row_h = self.screen_height / GRID_ROWS

        vis_x = int(vr.col_start * col_w)
        vis_y = int(vr.row_start * row_h)
        vis_w = int((vr.col_end - vr.col_start) * col_w)
        vis_h = int((vr.row_end - vr.row_start) * row_h)

        fog = pygame.Surface((self.screen_width, self.screen_height), pygame.SRCALPHA)
        fog.fill((0, 0, 0, 230))

        vis_rect = pygame.Rect(vis_x, vis_y, vis_w, vis_h)
        fog.fill((0, 0, 0, 0), vis_rect)

        self.surface.blit(fog, (0, 0))

        border_col = (120, 80, 40)
        pygame.draw.rect(self.surface, border_col, vis_rect, 3)
