"""
A* pathfinding on a discretized grid overlay of the CNC workspace.
Obstacles are inflated by the miniature radius + clearance to prevent collisions.
"""
import heapq
import math
from typing import Optional

from config.settings import (
    MINIATURE_RADIUS_MM,
    OBSTACLE_CLEARANCE_MM,
    PATHFINDING_GRID_COLS,
    PATHFINDING_GRID_ROWS,
    TABLE_HEIGHT_MM,
    TABLE_WIDTH_MM,
)


class AStarPathfinder:
    """
    A* pathfinder on a 2D grid representing the CNC table.

    Grid resolution: PATHFINDING_GRID_COLS x PATHFINDING_GRID_ROWS
    Each cell is (TABLE_WIDTH_MM / COLS) x (TABLE_HEIGHT_MM / ROWS) mm.

    Obstacles are circular regions around known miniature positions. Each obstacle is
    (x, y) or (x, y, base_radius); it blocks cells closer than
    base_radius + mover_radius + OBSTACLE_CLEARANCE_MM.
    """

    def __init__(self):
        self.cell_w = TABLE_WIDTH_MM / PATHFINDING_GRID_COLS
        self.cell_h = TABLE_HEIGHT_MM / PATHFINDING_GRID_ROWS
        self.obstacle_radius_mm = MINIATURE_RADIUS_MM * 2 + OBSTACLE_CLEARANCE_MM

    def mm_to_grid(self, x_mm: float, y_mm: float) -> tuple[int, int]:
        col = int(x_mm / self.cell_w)
        row = int(y_mm / self.cell_h)
        col = max(0, min(col, PATHFINDING_GRID_COLS - 1))
        row = max(0, min(row, PATHFINDING_GRID_ROWS - 1))
        return col, row

    def grid_to_mm(self, col: int, row: int) -> tuple[float, float]:
        x_mm = (col + 0.5) * self.cell_w
        y_mm = (row + 0.5) * self.cell_h
        return x_mm, y_mm

    def _build_obstacle_set(
        self,
        obstacles: list[tuple],
        mover_radius_mm: Optional[float] = None,
    ) -> set[tuple[int, int]]:
        """
        Mark grid cells as blocked if they fall within the inflated radius
        of any obstacle (another miniature).
        """
        blocked = set()
        mover_r = MINIATURE_RADIUS_MM if mover_radius_mm is None else mover_radius_mm

        for ob in obstacles:
            ox, oy = ob[0], ob[1]
            if len(ob) > 2:
                radius = ob[2] + mover_r + OBSTACLE_CLEARANCE_MM
            else:
                radius = self.obstacle_radius_mm
            inflation_cells = int(math.ceil(radius / min(self.cell_w, self.cell_h)))
            oc, orow = self.mm_to_grid(ox, oy)
            for dc in range(-inflation_cells, inflation_cells + 1):
                for dr in range(-inflation_cells, inflation_cells + 1):
                    nc, nr = oc + dc, orow + dr
                    if 0 <= nc < PATHFINDING_GRID_COLS and 0 <= nr < PATHFINDING_GRID_ROWS:
                        cx_mm, cy_mm = self.grid_to_mm(nc, nr)
                        dist = math.sqrt((cx_mm - ox) ** 2 + (cy_mm - oy) ** 2)
                        if dist < radius:
                            blocked.add((nc, nr))

        return blocked

    def find_path(
        self,
        start_mm: tuple[float, float],
        goal_mm: tuple[float, float],
        obstacles: list[tuple],
        mover_radius_mm: Optional[float] = None,
    ) -> list[tuple[float, float]]:
        """
        Find a path from start to goal in CNC mm coordinates,
        avoiding all obstacles.

        Returns:
            List of (x_mm, y_mm) waypoints from start to goal.
            Falls back to a straight line if no path exists.
        """
        start = self.mm_to_grid(*start_mm)
        goal = self.mm_to_grid(*goal_mm)

        if start == goal:
            return [start_mm, goal_mm]

        blocked = self._build_obstacle_set(obstacles, mover_radius_mm)

        # The token may already be touching a neighbour; never block its own start or goal.
        blocked.discard(goal)
        blocked.discard(start)

        path_grid = self._astar(start, goal, blocked)

        if not path_grid:
            return [start_mm, goal_mm]

        path_mm = [start_mm]
        for col, row in path_grid[1:-1]:
            path_mm.append(self.grid_to_mm(col, row))
        path_mm.append(goal_mm)

        return self._simplify_path(path_mm)

    def _astar(
        self,
        start: tuple[int, int],
        goal: tuple[int, int],
        blocked: set[tuple[int, int]],
    ) -> list[tuple[int, int]]:
        """
        Core A* algorithm on the grid.

        Uses 8-directional movement with Euclidean heuristic.
        """
        directions = [
            (0, -1, 1.0),
            (0, 1, 1.0),
            (-1, 0, 1.0),
            (1, 0, 1.0),
            (-1, -1, 1.414),
            (-1, 1, 1.414),
            (1, -1, 1.414),
            (1, 1, 1.414),
        ]

        def heuristic(a: tuple[int, int], b: tuple[int, int]) -> float:
            return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2)

        open_set: list[tuple[float, tuple[int, int]]] = []
        heapq.heappush(open_set, (0.0, start))

        came_from: dict[tuple[int, int], tuple[int, int]] = {}
        g_score: dict[tuple[int, int], float] = {start: 0.0}
        closed_set: set[tuple[int, int]] = set()

        while open_set:
            _, current = heapq.heappop(open_set)

            if current == goal:
                path = []
                node = current
                while node in came_from:
                    path.append(node)
                    node = came_from[node]
                path.append(start)
                path.reverse()
                return path

            if current in closed_set:
                continue
            closed_set.add(current)

            for dc, dr, cost in directions:
                nc, nr = current[0] + dc, current[1] + dr

                if not (0 <= nc < PATHFINDING_GRID_COLS and 0 <= nr < PATHFINDING_GRID_ROWS):
                    continue

                if (nc, nr) in blocked or (nc, nr) in closed_set:
                    continue

                if dc != 0 and dr != 0:
                    if (current[0] + dc, current[1]) in blocked or (current[0], current[1] + dr) in blocked:
                        continue

                tentative_g = g_score[current] + cost

                if tentative_g < g_score.get((nc, nr), float("inf")):
                    came_from[(nc, nr)] = current
                    g_score[(nc, nr)] = tentative_g
                    f_score = tentative_g + heuristic((nc, nr), goal)
                    heapq.heappush(open_set, (f_score, (nc, nr)))

        return []

    @staticmethod
    def _simplify_path(
        path: list[tuple[float, float]], epsilon_mm: float = 5.0
    ) -> list[tuple[float, float]]:
        """
        Ramer-Douglas-Peucker simplification to reduce the number of
        G-code moves while staying within epsilon of the original path.
        """
        if len(path) <= 2:
            return path

        def _rdp(points: list[tuple[float, float]], eps: float) -> list[tuple[float, float]]:
            if len(points) <= 2:
                return points

            d_max = 0.0
            idx = 0
            start = points[0]
            end = points[-1]

            for i in range(1, len(points) - 1):
                d = _perpendicular_dist(points[i], start, end)
                if d > d_max:
                    d_max = d
                    idx = i

            if d_max > eps:
                left = _rdp(points[: idx + 1], eps)
                right = _rdp(points[idx:], eps)
                return left[:-1] + right
            else:
                return [start, end]

        return _rdp(path, epsilon_mm)


def _perpendicular_dist(
    point: tuple[float, float],
    line_start: tuple[float, float],
    line_end: tuple[float, float],
) -> float:
    """Perpendicular distance from a point to a line segment."""
    dx = line_end[0] - line_start[0]
    dy = line_end[1] - line_start[1]
    if dx == 0 and dy == 0:
        return math.sqrt((point[0] - line_start[0]) ** 2 + (point[1] - line_start[1]) ** 2)
    t = max(
        0,
        min(
            1,
            ((point[0] - line_start[0]) * dx + (point[1] - line_start[1]) * dy)
            / (dx * dx + dy * dy),
        ),
    )
    proj_x = line_start[0] + t * dx
    proj_y = line_start[1] + t * dy
    return math.sqrt((point[0] - proj_x) ** 2 + (point[1] - proj_y) ** 2)
