"""agent-cu: one computer-use driver for every AI agent on this Hyprland box."""

from __future__ import annotations

from .errors import (
    AmbiguousQuery,
    CuError,
    MissingCapability,
    PointerError,
    UsageError,
    WindowNotFound,
)
from .model import Doctor, Element, Geometry, Monitor, Shot, Window
from .query import Query
from .session import Session

__all__ = [
    "AmbiguousQuery",
    "CuError",
    "Doctor",
    "Element",
    "Geometry",
    "MissingCapability",
    "Monitor",
    "PointerError",
    "Query",
    "Session",
    "Shot",
    "UsageError",
    "Window",
    "WindowNotFound",
]

__version__ = "0.1.0"
