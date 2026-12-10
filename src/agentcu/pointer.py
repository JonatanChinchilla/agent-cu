"""Pointer: absolute cursor targeting as closed-loop control over relative uinput.

libinput applies pointer acceleration, so one emitted `REL_X` unit does not move one
logical pixel. The loop reads the real position back through a `Cursor` port and repeats
until it lands, or fails loudly — see ADR 0002.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .errors import PointerError
from .ports import Cursor


@dataclass
class Pointer:
    """Absolute pointer built on a relative `Cursor`.

    The attempt budget is derived from the distance to travel, not a fixed 40: with a
    capped step of 100 px and a gain that may decay to 0.02, a fixed budget is a hard
    limit on *where* the pointer can go. On a 3840x2160 logical desktop at scale 1.0 it
    failed 1100 px short of the far corner and blamed a grabbed input that did not exist
    (ADR 0008).
    """

    cursor: Cursor
    tolerance: float = 2.0
    #: None derives the budget from the distance; a number pins it (tests do this).
    max_attempts: int | None = None
    step_cap: float = 100.0
    gain: float = 0.6
    min_gain: float = 0.02
    attempts: int = field(default=0, init=False)

    def budget_for(self, distance: float) -> int:
        """Attempts enough to cross `distance` after gain decay, plus recovery room.

        The loop halves the gain whenever a step does not improve the distance, down to
        `min_gain`, so the worst useful step is `step_cap * min_gain`. Budgeting for that
        worst case grows the allowance on big desktops without slowing small ones: the
        loop still exits as soon as it lands. 40 stays as the floor so a short move keeps
        room to recover from an overshoot.
        """
        if self.max_attempts is not None:
            return self.max_attempts
        minimum_step = max(self.step_cap * self.min_gain, self.min_gain)
        crossing = max(0.0, distance - self.tolerance) / minimum_step
        return max(40, int(crossing) + 10)

    def position(self) -> tuple[int, int]:
        return self.cursor.position()

    def move_to(self, x: float, y: float) -> tuple[int, int]:
        """Move the cursor to (x, y) in layout coordinates, or raise `PointerError`."""
        target_x, target_y = float(x), float(y)
        reached = self.cursor.position()
        gain = self.gain
        previous = math.hypot(target_x - reached[0], target_y - reached[1])
        budget = self.budget_for(previous)
        self.attempts = 0

        for _ in range(budget):
            self.attempts += 1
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
        raise PointerError((target_x, target_y), reached, attempts=budget)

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
