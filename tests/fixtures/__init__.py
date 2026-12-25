"""Test-only fallbacks for render tests in a media-free checkout."""
from contextlib import ExitStack, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from studio import effects, wardrobe
from .media import generate


@contextmanager
def defaults(skin,sounds):
    """Temporarily redirect the two optional local resource locations."""
    wardrobe.default_skin.cache_clear()
    effects.bundled.cache_clear()
    try:
        with patch.object(wardrobe,"DEFAULT",skin), patch.object(effects,"BANK",sounds):
            yield
    finally:
        wardrobe.default_skin.cache_clear()
        effects.bundled.cache_clear()


class RenderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.skin_dir=wardrobe.DEFAULT
        cls.sounds_dir=effects.BANK
        if cls.skin_dir.is_dir() and cls.sounds_dir.is_dir():
            return
        stack=ExitStack()
        cls.addClassCleanup(stack.close)
        tmp=Path(stack.enter_context(TemporaryDirectory()))
        cls.skin_dir,cls.sounds_dir=generate(tmp,fallback=True)
        stack.enter_context(defaults(cls.skin_dir,cls.sounds_dir))
