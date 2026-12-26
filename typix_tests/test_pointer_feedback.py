import time

from PIL import Image
import pygame

from qtypix.display import SdlDisplay
from qtypix.pointer_feedback import Feedback
from qmlite.touch import Gestures


BOX = (100, 100, 299, 219)
INNER = (130, 130, 180, 180)


def test_hover_press_drag_and_touch_are_presentation_only():
    feedback = Feedback()
    feedback.targets((BOX, INNER), 1)
    feedback.event("move", (150, 150))
    assert feedback.selected() == (INNER, False)
    feedback.event("down", (150, 150))
    assert feedback.selected() == (INNER, True)
    feedback.event("move", (230, 150))
    feedback.event("move", (150, 150))
    assert feedback.selected() is None  # A dragged pointer does not look armed again.
    feedback.event("up", (150, 150))
    assert feedback.selected() == (INNER, False)
    feedback.event("down", (150, 150), touch=True)
    assert feedback.selected() == (INNER, True)
    feedback.event("up", (150, 150), touch=True)
    assert feedback.selected() is None
    feedback.event("move", (50, 50))
    assert feedback.selected() is None


def test_new_screen_and_focus_cancel_the_pressed_outline():
    feedback = Feedback()
    feedback.targets((BOX,), 1)
    feedback.event("down", (150, 150))
    feedback.targets((BOX,), 1)
    assert feedback.selected() == (BOX, True)
    feedback.targets((BOX,), 2)
    assert feedback.selected() is None
    feedback.event("down", (150, 150))
    feedback.clear()
    assert feedback.selected() is None


def test_real_sdl_hover_does_not_send_navigation_and_press_still_clicks(monkeypatch):
    # One exact-size dummy surface makes pixel assertions deterministic. SDL owns
    # presentation in its own thread, as on the handheld.
    monkeypatch.setattr(pygame.display, "get_desktop_sizes", lambda: [(1200, 1000)])
    display = SdlDisplay(window=True)
    background = (16, 20, 26)
    image = Image.new("RGB", (1024, 768), background)
    image.info.update(control_regions=(BOX,), control_view=1)

    def wait_for(color):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if pygame.display.get_surface().get_at((150, 100))[:3] == color:
                return
            time.sleep(.01)
        assert pygame.display.get_surface().get_at((150, 100))[:3] == color

    try:
        display.show(image)
        wait_for(background)
        display.pointer.take()
        pygame.event.post(pygame.event.Event(pygame.MOUSEMOTION, pos=(150, 150), rel=(0, 0), buttons=(0, 0, 0)))
        wait_for((202, 171, 106))
        assert display.pointer.take() == []
        pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(150, 150)))
        wait_for((255, 240, 180))
        down = display.pointer.take()
        pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=(150, 150)))
        wait_for((202, 171, 106))
        gesture = Gestures(lambda: [(BOX, "OPEN")])
        keys = [key for event in down + display.pointer.take() for key in gesture.feed(*event)]
        assert [key.name for key in keys] == ["OPEN"]
        pygame.event.post(pygame.event.Event(pygame.MOUSEMOTION, pos=(20, 20), rel=(-130, -130), buttons=(0, 0, 0)))
        wait_for(background)
        pygame.event.post(pygame.event.Event(pygame.FINGERDOWN, finger_id=1, x=150 / 1024, y=150 / 768))
        wait_for((255, 240, 180))
        pygame.event.post(pygame.event.Event(pygame.WINDOWFOCUSLOST))
        wait_for(background)
    finally:
        display.close()
    assert not display._thread.is_alive()
