"""
Spell and visual effects renderer.
Draws cones, circles, lines, and auras locked to miniature positions and orientations.
"""
import math
import time
from typing import Callable

import pygame

from core.coordinates import CoordinateTransformer
from core.state_bus import ActiveEffect


class EffectManager:
    """
    Renders various D&D spell effects on the projector surface.

    Each effect type has a dedicated render function that draws the effect
    relative to the source miniature's position and orientation.
    """

    def __init__(self, transformer: CoordinateTransformer):
        self.transformer = transformer

    def render_effect(
        self,
        surface: pygame.Surface,
        effect: ActiveEffect,
        mm_to_screen: Callable[[float, float], tuple[int, int]],
    ):
        """Dispatch to the appropriate effect renderer."""
        elapsed = time.time() - effect.start_time
        progress = elapsed / effect.duration

        if effect.effect_type == "cone":
            self._render_cone(surface, effect, mm_to_screen, progress)
        elif effect.effect_type == "circle":
            self._render_circle(surface, effect, mm_to_screen, progress)
        elif effect.effect_type == "line":
            self._render_line(surface, effect, mm_to_screen, progress)
        elif effect.effect_type == "aura":
            self._render_aura(surface, effect, mm_to_screen, progress)

    @staticmethod
    def _mm_len(length_mm: float, effect: ActiveEffect,
                mm_to_screen: Callable[[float, float], tuple[int, int]]) -> int:
        """Convert a length on the table (mm) to projector pixels."""
        x0, _ = mm_to_screen(effect.target_x_mm, effect.target_y_mm)
        x1, _ = mm_to_screen(effect.target_x_mm + length_mm, effect.target_y_mm)
        return abs(x1 - x0)

    def _render_cone(
        self,
        surface: pygame.Surface,
        effect: ActiveEffect,
        mm_to_screen: Callable[[float, float], tuple[int, int]],
        progress: float,
    ):
        """
        Render a cone effect (e.g., Dragon's Breath, Burning Hands).
        Originates from the miniature and extends in its facing direction.
        """
        color = effect.params.get("color", (255, 100, 0))
        length_mm = effect.params.get("length_mm", 300.0)
        angle_spread_deg = effect.params.get("angle_spread_deg", 60.0)

        alpha = int(255 * (1.0 - progress))
        color_surf = pygame.Surface(surface.get_size(), pygame.SRCALPHA)

        sx, sy = mm_to_screen(effect.target_x_mm, effect.target_y_mm)

        source_mini = effect.params.get("source_theta_deg", 0.0)
        theta_rad = math.radians(source_mini)

        half_spread = math.radians(angle_spread_deg / 2.0)

        points = [(sx, sy)]

        steps = 20
        for i in range(steps + 1):
            t = -half_spread + (2 * half_spread * i / steps)
            angle = theta_rad + t
            ex = effect.target_x_mm + length_mm * math.cos(angle)
            ey = effect.target_y_mm + length_mm * math.sin(angle)
            px, py = mm_to_screen(ex, ey)
            points.append((px, py))

        if len(points) >= 3:
            pygame.draw.polygon(color_surf, (*color, alpha), points)
            surface.blit(color_surf, (0, 0))

    def _render_circle(
        self,
        surface: pygame.Surface,
        effect: ActiveEffect,
        mm_to_screen: Callable[[float, float], tuple[int, int]],
        progress: float,
    ):
        """
        Render a circular area effect (e.g., Fireball, Cloudkill).
        Expands from center to full radius over the duration.
        """
        color = effect.params.get("color", (255, 50, 0))
        radius_mm = effect.params.get("radius_mm", 200.0)

        alpha = int(255 * (1.0 - progress))
        color_surf = pygame.Surface(surface.get_size(), pygame.SRCALPHA)

        cx, cy = mm_to_screen(effect.target_x_mm, effect.target_y_mm)

        current_radius_mm = radius_mm * min(1.0, progress * 2.0)
        px_radius = self._mm_len(current_radius_mm, effect, mm_to_screen)

        if px_radius > 0:
            pygame.draw.circle(
                color_surf, (*color, alpha), (cx, cy), px_radius
            )
            pygame.draw.circle(
                color_surf, (*color, min(255, alpha + 50)), (cx, cy), px_radius, 2
            )

        surface.blit(color_surf, (0, 0))

    def _render_line(
        self,
        surface: pygame.Surface,
        effect: ActiveEffect,
        mm_to_screen: Callable[[float, float], tuple[int, int]],
        progress: float,
    ):
        """
        Render a line effect (e.g., Lightning Bolt).
        Shoots from source to target.
        """
        color = effect.params.get("color", (100, 150, 255))
        width_px = max(4, self._mm_len(effect.params.get("width_mm", 20.0), effect, mm_to_screen))

        alpha = int(255 * (1.0 - progress))
        color_surf = pygame.Surface(surface.get_size(), pygame.SRCALPHA)

        sx, sy = mm_to_screen(effect.target_x_mm, effect.target_y_mm)

        end_x_mm = effect.params.get("end_x_mm", effect.target_x_mm + 300.0)
        end_y_mm = effect.params.get("end_y_mm", effect.target_y_mm)
        ex, ey = mm_to_screen(end_x_mm, end_y_mm)

        current_progress = min(1.0, progress * 3.0)
        mid_x = int(sx + (ex - sx) * current_progress)
        mid_y = int(sy + (ey - sy) * current_progress)

        pygame.draw.line(
            color_surf, (*color, alpha), (sx, sy), (mid_x, mid_y), width_px
        )

        for offset in range(-2, 3):
            if offset != 0:
                jitter_alpha = max(0, alpha - abs(offset) * 40)
                pygame.draw.line(
                    color_surf,
                    (*color, jitter_alpha),
                    (sx + offset, sy + offset),
                    (mid_x + offset, mid_y + offset),
                    1,
                )

        surface.blit(color_surf, (0, 0))

    def _render_aura(
        self,
        surface: pygame.Surface,
        effect: ActiveEffect,
        mm_to_screen: Callable[[float, float], tuple[int, int]],
        progress: float,
    ):
        """
        Render a pulsing aura around a miniature (e.g., Bless, Bane).
        """
        color = effect.params.get("color", (255, 255, 100))
        radius_mm = effect.params.get("radius_mm", 100.0)

        pulse = 0.5 + 0.5 * math.sin(progress * math.pi * 4)
        alpha = int(150 * pulse * (1.0 - progress))
        color_surf = pygame.Surface(surface.get_size(), pygame.SRCALPHA)

        cx, cy = mm_to_screen(effect.target_x_mm, effect.target_y_mm)
        px_radius = self._mm_len(radius_mm, effect, mm_to_screen)

        pygame.draw.circle(
            color_surf, (*color, alpha), (cx, cy), px_radius, 3
        )

        inner_radius = int(px_radius * (0.7 + 0.3 * pulse))
        pygame.draw.circle(
            color_surf, (*color, alpha // 2), (cx, cy), inner_radius, 2
        )

        surface.blit(color_surf, (0, 0))
