from ..config import Settings
from .fakes import FakeGemini, FakeHindsight


def build_gemini(settings: Settings):
    if settings.gemini_adapter == 'fake':
        return FakeGemini()
    if settings.gemini_adapter == 'real':
        from .real import RealGemini
        return RealGemini()
    raise ValueError('Unknown Gemini adapter')


def build_hindsight(settings: Settings):
    if settings.hindsight_adapter == 'fake':
        return FakeHindsight()
    if settings.hindsight_adapter == 'real':
        from .real import RealHindsight
        return RealHindsight()
    raise ValueError('Unknown Hindsight adapter')
