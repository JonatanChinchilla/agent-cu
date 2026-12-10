"""Capturing awkward windows: partly off-screen, off-screen entirely, degenerate (#2).

`grim -g` fails with "supplied geometry did not intersect with any outputs" when the
rectangle it is handed touches no output, and exits 0 without a file when the region is
empty. Neither may reach a caller as an empty image reported as success.
"""

from __future__ import annotations

import dataclasses
import struct
from pathlib import Path

import pytest

from agentcu.errors import UsageError
from agentcu.model import Geometry
from tests.conftest import load_windows

OUT = Path("/tmp/agent-cu-tests/edge.png")


def _window(class_: str = "herdr-app", **changes):
    original = next(w for w in load_windows() if w.class_ == class_)
    return dataclasses.replace(original, **changes)


def test_a_partly_offscreen_window_is_clamped_to_its_monitor(desktop):
    """DP-1 spans 0,0..2400,1350 logically; a window at x=-20 loses the 20 px on the left."""
    desktop["hypr"].replace([_window(geometry=Geometry(-20, -10, 1296, 958))])
    shot = desktop["session"].shot(window="class:herdr-app", out=OUT)
    assert desktop["screen"].calls[-1][0] == "0,0 1276x948"
    assert shot.geometry.as_grim() == "0,0 1276x948"


def test_a_window_entirely_outside_every_output_is_a_clear_error(desktop):
    desktop["hypr"].replace([_window(geometry=Geometry(4000, 3000, 400, 300))])
    with pytest.raises(UsageError) as caught:
        desktop["session"].shot(window="class:herdr-app", out=OUT)
    message = str(caught.value)
    assert "0x556e2d6a4100" in message and "4000,3000 400x300" in message
    assert desktop["screen"].calls == [], "grim must not be asked to render nothing"


def test_a_zero_width_window_is_a_clear_error_and_never_reaches_grim(desktop):
    desktop["hypr"].replace([_window(geometry=Geometry(312, 287, 0, 958))])
    with pytest.raises(UsageError) as caught:
        desktop["session"].shot(window="class:herdr-app", out=OUT)
    assert "no area to capture" in str(caught.value)
    assert desktop["screen"].calls == []


def test_a_minimised_window_is_a_clear_error_for_read(desktop):
    desktop["hypr"].replace([_window(geometry=Geometry(0, 0, 0, 0))])
    with pytest.raises(UsageError) as caught:
        desktop["session"].read(window="class:herdr-app")
    assert "herdr-app" in str(caught.value) and "0,0 0x0" in str(caught.value)
    assert desktop["screen"].calls == []


def test_read_of_a_healthy_window_still_works(desktop):
    result = desktop["session"].read(window="class:herdr-app")
    assert result["window"] == "0x556e2d6a4100"
    assert result["text"]


def test_a_stale_png_is_not_reported_as_the_new_shot(desktop, tmp_path, monkeypatch):
    """grim exiting 0 without writing must not resurface the previous file."""
    from agentcu import shot as shot_mod

    screen = shot_mod.Grim()
    monkeypatch.setattr(shot_mod, "run", lambda *a, **k: b"")
    out = tmp_path / "out.png"
    out.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 25)
    with pytest.raises(Exception) as caught:
        screen.capture(Geometry(0, 0, 10, 10), out)
    assert "no image" in str(caught.value)
    assert not out.exists(), "the stale file must be removed before grim runs"


def test_whole_desktop_capture_is_never_clamped(desktop):
    shot = desktop["session"].shot(out=OUT)
    assert shot.geometry.as_grim() == "0,0 2400x1350"
    assert desktop["screen"].calls[-1][0] == "0,0 2400x1350"


def test_a_window_outside_its_own_monitor_is_refused(desktop):
    """Clamping uses the window's OWN monitor, not the union of all outputs.

    A window Hyprland reports on monitor 7 but positioned far from monitor 7's rectangle is
    a stale layout; capturing it would silently produce another output's pixels.
    """
    from agentcu.model import Monitor

    desktop["hypr"]._monitors = [
        Monitor(name="ODD", id=7, geometry=Geometry(5000, 5000, 1920, 1080), scale=1.0, focused=True)
    ]
    desktop["hypr"].replace([_window(monitor=7, geometry=Geometry(9000, 9000, 400, 300))])
    with pytest.raises(UsageError) as caught:
        desktop["session"].shot(window="class:herdr-app", out=OUT)
    assert "outside every output" in str(caught.value)
    assert desktop["screen"].calls == []


def test_a_window_at_its_monitor_s_origin_is_kept_whole(desktop):
    from agentcu.model import Monitor

    desktop["hypr"]._monitors = [
        Monitor(name="OFF", id=7, geometry=Geometry(1920, 0, 1920, 1080), scale=1.0, focused=True)
    ]
    desktop["hypr"].replace([_window(monitor=7, geometry=Geometry(1920, 0, 1000, 800))])
    shot = desktop["session"].shot(window="class:herdr-app", out=OUT)
    assert shot.geometry.as_grim() == "1920,0 1000x800"
    assert shot.scale == 1.0


def _chunk(kind: bytes, payload: bytes) -> bytes:
    import zlib

    return (
        struct.pack(">I", len(payload))
        + kind
        + payload
        + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)
    )


def _png(width: int, height: int) -> bytes:
    import zlib

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + b"\xff\x00\x00" * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(raw))
        + _chunk(b"IEND", b"")
    )


def test_png_size_reads_a_real_chunk_stream(tmp_path):
    from agentcu.shot import png_size

    path = tmp_path / "good.png"
    path.write_bytes(_png(3, 4))
    assert png_size(path) == (3, 4)


def test_png_size_rejects_a_truncated_file_the_signature_alone_would_accept(tmp_path):
    """A cut-off capture has the signature and 24 bytes; only the chunk stream shows it."""
    from agentcu.shot import png_size

    path = tmp_path / "truncated.png"
    path.write_bytes(_png(3, 4)[:-20])  # complete IHDR, no IEND
    with pytest.raises(Exception) as caught:
        png_size(path)
    assert "truncated" in str(caught.value)
    assert "53 bytes" in str(caught.value)


def test_png_size_rejects_a_header_without_a_chunk_stream(tmp_path):
    from agentcu.shot import png_size

    path = tmp_path / "signature-only.png"
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 25)
    with pytest.raises(Exception) as caught:
        png_size(path)
    assert "not a readable PNG" in str(caught.value)


def test_png_size_rejects_a_file_under_the_minimal_png_size(tmp_path):
    """Too short to hold even IHDR+IEND: rejected before any chunk is trusted."""
    from agentcu.shot import png_size

    path = tmp_path / "tiny.png"
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 10_000) + b"IHDR" + b"\x00" * 20)
    with pytest.raises(Exception) as caught:
        png_size(path)
    assert "not a readable PNG" in str(caught.value)


def test_png_size_rejects_a_chunk_that_overruns_the_file(tmp_path):
    """A plausible IHDR followed by a chunk length past EOF: truncation, not a crash."""
    from agentcu.shot import png_size

    body = _png(3, 4)
    # keep the real IHDR, then append a chunk header promising 10 kB that is not there
    path = tmp_path / "overrun.png"
    path.write_bytes(body[:-12] + struct.pack(">I", 10_000) + b"IDAT" + b"\x00" * 8)
    with pytest.raises(Exception) as caught:
        png_size(path)
    assert "truncated" in str(caught.value)
