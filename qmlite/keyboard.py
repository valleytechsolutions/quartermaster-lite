"""Q20 guidance and visible keyboard focus without remapping the keyboard firmware."""
from quartermaster.ui.screens.base import Screen
from quartermaster.ui.gfx import GOLD, LINE, MUTED, SURFACE, TEXT


class Controls(Screen):
    title = "Keyboard & touch"

    def hints(self, app):
        return [("Esc", "Back")]

    def render(self, c, app):
        pass  # Native Lite layout.


def render(ui, c):
    sections = (
        ("Q20 keyboard", "Use the internal Pi switch position. Letters type normally; use the keyboard's arrow layer for directions."),
        ("Trackpad", "Caps Lock off: point and click. Caps Lock on: scroll. Hold Ctrl for finer pointer movement; Alt increases speed."),
        ("Touch", "Tap the control itself. Swipe lists up or down, or drag the scrollbar. Back is always at the top left."),
        ("Keyboard navigation", "Enter activates a selection. Tab / Shift+Tab focus visible controls. Esc goes back. Menu opens Actions; F1 opens this guide."),
        ("Editing", "Left/Right move the cursor; Home/End move to an edge. Shift selects; Ctrl+A selects all. Backspace erases left; Delete erases right."),
    )
    y = 86
    for title, detail in sections:
        lines = c.wrap(detail, 616, ui.tiny)
        height = 38 + len(lines) * 22
        c.rect((22, y, 698, y + height), fill=SURFACE, outline=LINE, radius=12)
        c.text((40, y + 12), title, ui.small, GOLD)
        for i, line in enumerate(lines):
            c.text((40, y + 38 + i * 22), line, ui.tiny, MUTED)
        y += height + 10


class Focus:
    def __init__(self):
        self.screen = None
        self.index = None
        self.signature = ()

    def reset(self):
        self.index = None

    def targets(self, ui):
        signature = tuple(ui.targets)
        if self.screen is not ui.view or signature != self.signature:
            self.screen = ui.view
            self.signature = signature
            self.reset()
        return ui.targets

    def move(self, ui, backwards=False):
        targets = self.targets(ui)
        if targets:
            if self.index is None:
                self.index = len(targets) - 1 if backwards else 0
            else:
                self.index = (self.index + (-1 if backwards else 1)) % len(targets)

    def selected(self, ui):
        targets = self.targets(ui)
        if self.index is not None and self.index < len(targets):
            return targets[self.index]

    def draw(self, ui, canvas):
        target = self.selected(ui)
        if target:
            (x, y, right, bottom), _ = target
            canvas.rect((max(1, x - 2), max(1, y - 2), min(718, right + 2), min(718, bottom + 2)),
                        outline=TEXT, radius=10)
