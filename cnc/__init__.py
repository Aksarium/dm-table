try:
    from cnc.cnc_driver import CNCDriver
    from cnc.pathfinding import AStarPathfinder
except ImportError:
    CNCDriver = None
    AStarPathfinder = None