"""Presentation-only checks for the eight Lite home illustrations."""

from types import SimpleNamespace

from PIL import Image, ImageChops
import pytest

from qmlite import home_icons, render
from quartermaster.ui import gfx, icons, screens


class Menu(screens.Home):
    def subtitle(self, label, app):
        return "Sample", gfx.MUTED


def home(theme="dark", selection=0):
    gfx.set_theme(theme)
    try:
        ui = render.LiteUI()
        view = Menu()
        view.index = selection
        app = SimpleNamespace(gps=SimpleNamespace(snapshot=lambda: {"valid": True}),
                              wardriving=False, recon_running=False, cfg={},
                              hw=SimpleNamespace(adapters=[], bluetooth=[], stalled=False), nodes=SimpleNamespace(in_use=lambda: []))
        canvas = gfx.Canvas((720, 720))
        ui.home(canvas, app, view, 720)
        return canvas.image, ui.targets
    finally:
        gfx.set_theme("dark")


@pytest.mark.parametrize("theme", list(gfx.THEMES))
def test_illustrations_clear_shortcuts_and_labels_in_all_themes(theme):
    frame, targets = home(theme)
    symbols = frame.info["idle_symbols"]
    assert len(symbols) == len(targets) == 8
    for s, (bounds, _) in zip(symbols, targets):
        x0, y0, x1, y1 = bounds
        w, h = home_icons.SIZE
        assert x0 < s.x < s.x+w < x1
        assert y0 + 24 <= s.y < s.y+h <= y1 - 78
        region = frame.crop((s.x, s.y, s.x+w, s.y+h))
        assert region.tobytes() == s.draw(0).tobytes()
        assert s.ink != s.paper and s.accent != s.paper
    selected, other_targets = home(theme, 7)
    assert targets == other_targets
    assert selected.info["idle_symbols"][-1].paper != symbols[-1].paper


def test_loop_is_staggered_has_no_stale_pixels_and_preserves_targets():
    frame, targets = home()
    symbols = frame.info["idle_symbols"]
    original = frame.tobytes()
    poses = [0] * len(symbols)
    painted = frame.copy()
    moved = set()
    # Compare incremental painting to a complete frame through wrap and a missed frame.
    instants = [(n+.5)/home_icons.FPS for n in range(home_icons.CYCLE)] + [6.02, 29.5, 45.25]
    for elapsed in instants:
        current = [s.pose(elapsed) for s in symbols]
        assert sum(bool(p) for p in current) <= 2
        reference = frame.copy()
        for i, s in enumerate(symbols):
            pose = current[i]
            assert pose == s.pose(elapsed + 12)
            if pose:
                reference.paste(s.draw(pose), (s.x, s.y))
            if poses[i] != pose:
                patch = s.draw(pose)
                painted.paste(patch, (s.x, s.y))
                if ImageChops.difference(s.draw(0), patch).getbbox():
                    moved.add(s.name)
        poses = current
        assert ImageChops.difference(reference, painted).getbbox() is None
    assert len(targets) == len(moved) == 8
    assert frame.tobytes() == original


def test_both_node_marks_keep_their_full_silhouettes_and_clear_space():
    frame, _ = home(selection=7)
    mark = frame.info["idle_symbols"][-1]
    assert mark.name == "node"
    plain = mark.draw()
    for x, y, mask in ((3, 7, icons.biscuit(58)), (67, 9, icons.jcmk(54))):
        expected = Image.new("RGB", mask.size, mark.paper)
        expected.paste(mark.ink, (0, 0, *mask.size), mask)
        assert plain.crop((x, y, x+mask.width, y+mask.height)).tobytes() == expected.tobytes()
    for step in range(home_icons.ACTIVE_FRAMES):
        assert mark.draw(step).crop((62, 0, 67, 72)).getcolors() == [(5*72, mark.paper)]
