"""Presentation-only pointer feedback; activation remains with the gesture reader."""

from qmlite.touch import TAP_SLOP


class Feedback:
    def __init__(self):
        self.regions, self.view = (), None
        self.clear()

    def clear(self):
        self.position = self.origin = self.pressed = None
        self.dragged = False
        self.touch = False

    def targets(self, regions, view):
        regions = tuple(regions)
        if (regions, view) != (self.regions, self.view):
            self.clear()
        self.regions, self.view = regions, view

    def hit(self, point):
        if point is not None:
            x, y = point
            for box in reversed(self.regions):
                if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                    return box
        return None

    def event(self, kind, point, touch=False):
        if kind == "down":
            self.origin, self.touch = point, touch
            self.pressed = self.hit(point)
            self.dragged = False
        elif self.origin is not None and touch != self.touch:
            return
        self.position = point
        if self.origin is not None and kind == "move":
            if max(abs(a - b) for a, b in zip(point, self.origin)) > TAP_SLOP:
                self.dragged = True
        if kind == "up":
            self.origin = self.pressed = None
            self.dragged = False
            if touch:
                self.position = None

    def selected(self):
        box = self.hit(self.position)
        if self.origin is not None:
            return (box, True) if box and box == self.pressed and not self.dragged else None
        return (box, False) if box else None
