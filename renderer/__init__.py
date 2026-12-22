try:
    from renderer.renderer import ProjectorRenderer
    from renderer.effects import EffectManager
except ImportError:
    ProjectorRenderer = None
    EffectManager = None