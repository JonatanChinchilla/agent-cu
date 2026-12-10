"""Errors the driver raises, each naming the capability that failed."""

from __future__ import annotations


class CuError(Exception):
    """Base class. `capability` names the row of `cu doctor` that explains it."""

    exit_code = 1

    def __init__(self, message: str, *, capability: str | None = None) -> None:
        super().__init__(message)
        self.capability = capability


class UsageError(CuError):
    """The caller asked for something the interface does not do."""

    exit_code = 2


class MissingCapability(CuError):
    """The desktop cannot do this here; run `cu doctor` for the evidence."""


class StaleTarget(CuError):
    """A point derived from an earlier Shot no longer describes the same place."""

    def __init__(self, message: str, *, capability: str = "pointer") -> None:
        super().__init__(message, capability=capability)


class WindowNotFound(CuError):
    """No window matched the query."""

    def __init__(self, query: str) -> None:
        super().__init__(f"no window matches {query!r}", capability="windows")


class AmbiguousQuery(CuError):
    """More than one window matched at the winning precedence level."""

    def __init__(self, query: str, candidates: list) -> None:
        self.candidates = candidates
        listing = "\n".join(
            f"  address:{w.address}  class:{w.class_}  title:{w.title}" for w in candidates
        )
        super().__init__(
            f"{query!r} matches {len(candidates)} windows; address one of them:\n{listing}",
            capability="windows",
        )


class PointerError(CuError):
    """The cursor did not converge on the target within the attempt budget.

    Carries both points as fields so a caller can log, retry or widen the tolerance
    without re-parsing the message.
    """

    def __init__(
        self,
        target: tuple[float, float],
        reached: tuple[float, float],
        *,
        attempts: int | None = None,
    ) -> None:
        self.target = target
        self.reached = reached
        self.attempts = attempts
        spent = f" after {attempts} attempts" if attempts is not None else ""
        super().__init__(
            f"cursor stuck at {reached[0]:.0f},{reached[1]:.0f} while moving to "
            f"{target[0]:.0f},{target[1]:.0f}{spent}; input may be grabbed by the focused "
            "window",
            capability="pointer",
        )


class PointerBusy(CuError):
    """Another process held the pointer lock for longer than the caller would wait.

    Raised rather than running anyway: two closed loops reading each other's cursor
    motion look exactly like a stuck cursor, so a caller that wants to overlap must say so
    with a longer timeout instead of getting silent corruption (ADR 0002).
    """

    def __init__(self, holder: str, waited: float) -> None:
        self.holder = holder
        self.waited = waited
        where = f"{holder} has held" if holder else "another process has held"
        super().__init__(
            f"pointer is busy: {where} the pointer lock for more than {waited:g}s; "
            "retry, or raise the timeout if that call is legitimately slow",
            capability="pointer",
        )
