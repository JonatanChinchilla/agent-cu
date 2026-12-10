"""Pointer: absolute cursor targeting as closed-loop control over relative uinput.

libinput applies pointer acceleration, so one emitted `REL_X` unit does not move one
logical pixel. The loop reads the real position back through a `Cursor` port and repeats
until it lands, or fails loudly — see ADR 0002.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .errors import PointerError
from .ports import Cursor


@dataclass
class Pointer:
    """Absolute pointer built on a relative `Cursor`."""

    cursor: Cursor
    tolerance: float = 2.0
    max_attempts: int = 40
    step_cap: float = 100.0
    gain: float = 0.6
    min_gain: float = 0.02

    def position(self) -> tuple[int, int]:
        return self.cursor.position()

    def move_to(self, x: float, y: float) -> tuple[int, int]:
        """Move the cursor to (x, y) in layout coordinates, or raise `PointerError`."""
        target_x, target_y = float(x), float(y)
        reached = self.cursor.position()
        gain = self.gain
        previous = math.hypot(target_x - reached[0], target_y - reached[1])

        for _ in range(self.max_attempts):
            dx = target_x - reached[0]
            dy = target_y - reached[1]
            distance = math.hypot(dx, dy)
            if distance <= self.tolerance:
                return reached
            step = self._step(dx, dy, gain)
            if step == (0, 0):
                break
            self.cursor.move_relative(*step)
            reached = self.cursor.position()
            new_distance = math.hypot(target_x - reached[0], target_y - reached[1])
            if new_distance >= previous:
                # Overshot or the compositor ignored us: back the gain off and retry.
                gain = max(gain / 2.0, self.min_gain)
            previous = new_distance

        if math.hypot(target_x - reached[0], target_y - reached[1]) <= self.tolerance:
            return reached
        raise PointerError((target_x, target_y), reached)

    def _step(self, dx: float, dy: float, gain: float) -> tuple[int, int]:
        """One clamped, proportional relative step, never smaller than 1 px."""
        speed = max(float(getattr(self.cursor, "speed", 1.0) or 1.0), 0.05)
        scale = gain / speed
        limit = min(self.step_cap, max(abs(dx), abs(dy)))
        step_x = max(-limit, min(limit, dx * scale))
        step_y = max(-limit, min(limit, dy * scale))
        out_x = int(math.copysign(max(1.0, abs(step_x)), step_x)) if step_x else 0
        out_y = int(math.copysign(max(1.0, abs(step_y)), step_y)) if step_y else 0
        return (out_x, out_y)

    def click_at(self, x: float, y: float, button: str = "left") -> tuple[int, int]:
        landed = self.move_to(x, y)
        self.cursor.click(button)
        return landed
