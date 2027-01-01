"""Checks for the CM5 control geometry, in both direct and touch navigation."""

from types import SimpleNamespace

import pytest

from qmlite import compass, display, render, touch
from quartermaster.ui import gfx, screens


@pytest.mark.parametrize("theme", list(gfx.THEMES))
@pytest.mark.parametrize("bottom", [render.BODY_BOTTOM, render.BODY_BOTTOM - 126])
def test_grid_matches_home_navigation(theme, bottom):
    class Menu(screens.Home):
        def subtitle(self, label, app):
            return "3 radios", gfx.MUTED

    gfx.set_theme(theme)
    try:
        menu = Menu()
        ui = render.LiteUI()
        app = SimpleNamespace(gps=SimpleNamespace(snapshot=lambda: {"valid": True, "satellites": 14}),
                              wardriving=False, recon_running=False, cfg={}, hw=SimpleNamespace(adapters=[], bluetooth=[], stalled=False),
                              nodes=SimpleNamespace(in_use=lambda: []))
        ui.home(gfx.Canvas((720, 720)), app, menu, bottom)
        assert len(ui.targets) == len(menu.TILES) == 8
        for index, ((x0, y0, x1, y1), key) in enumerate(ui.targets):
            assert 0 <= x0 < x1 < 720 and render.HEADER <= y0 < y1 <= bottom
            assert key == menu.TILES[index][0]
            gesture = touch.Gestures(lambda: ui.targets)
            assert gesture.hit((x0 + x1) // 2, (y0 + y1) // 2) == key
            menu.index = index
            menu.handle(touch.key("DOWN"), app)
            other = ui.targets[menu.index][0]
            assert other[0] == x0 and other[1] != y0
        assert compass.masthead(gfx.Canvas()).size == (680, 200)
    finally:
        gfx.set_theme("dark")


def test_sdl_pipe_is_owned_by_display(monkeypatch):
    monkeypatch.setattr(touch, "EvdevInput", lambda: pytest.fail("SDL read the global keyboard"))
    screen = display.MemoryDisplay()
    try:
        reader = touch.open_input(screen, touch.Gestures())
        screen.pointer.put("key", "ENTER", "", 0)
        assert [k.name for k in reader.poll(0)] == ["ENTER"]
        reader.close()
        screen.pointer.put("key", "A", "a", 0)
        assert len(screen.pointer.take()) == 1
    finally:
        screen.close()


def test_sdl_keyboard_event_is_delivered_once():
    pygame = pytest.importorskip("pygame")
    screen = display.SdlDisplay(window=True)
    try:
        reader = touch.open_input(screen, touch.Gestures())
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, unicode="\r"))
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_a, unicode="a"))
        import time
        seen, end = [], time.monotonic() + 3
        while len(seen) < 2 and time.monotonic() < end:
            seen.extend(reader.poll(0.05))
        assert [(k.name, k.char) for k in seen] == [("ENTER", ""), ("A", "a")]
        assert reader.poll(.02) == []
        reader.close()
    finally:
        screen.close()


def test_unavailable_display_closes_input_fds(monkeypatch):
    import os
    captured = []

    def unavailable(screen):
        captured.extend([screen.pointer.fd, screen.pointer._wake])
        screen.error = OSError("No monitor")
        screen._ready.set()

    monkeypatch.setattr(display.SdlDisplay, "_run", unavailable)
    with pytest.raises(OSError, match="No monitor"):
        display.SdlDisplay(window=True)
    assert len(captured) == 2
    for fd in captured:
        with pytest.raises(OSError):
            os.fstat(fd)


def test_slow_display_cannot_report_success_without_a_window(monkeypatch):
    cancelled = []

    def blocked(screen):
        if screen._stop.wait(2):
            cancelled.append(True)

    monkeypatch.setattr(display.SdlDisplay, "_run", blocked)
    monkeypatch.setattr(display, "OPEN_TIMEOUT", .05)
    with pytest.raises(TimeoutError):
        display.SdlDisplay(window=True)
    assert cancelled == [True]
