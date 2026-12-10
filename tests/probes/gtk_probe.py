"""A GTK 3 probe: a multiline view, an entry, and a log of every text change.

The probe records what actually arrives, independently of the code that typed it: the
widget's own buffer and a `changed` signal handler both write to a log file, so a test can
compare the delivered bytes against what `cu type` was asked to send.

    python3 gtk_probe.py --log /tmp/agent-cu/probe.log --ready /tmp/agent-cu/probe.ready

Type into the focused entry; the last line of the log is the running repr of its contents.
"""
from __future__ import annotations

import argparse
import sys


def main() -> int:
    import gi

    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk

    parser = argparse.ArgumentParser()
    parser.add_argument("--log", default="/tmp/agent-cu/probe.log")
    parser.add_argument("--ready", default="/tmp/agent-cu/probe.ready")
    parser.add_argument("--title", default="agent-cu probe")
    args = parser.parse_args()

    log_path = args.log
    seen: list[str] = []

    def record(tag: str, text: str) -> None:
        with open(log_path, "a", encoding="utf-8") as handle:
            handle.write(f"{tag}\t{text!r}\n")
            handle.flush()

    window = Gtk.Window(title=args.title)
    window.set_default_size(520, 240)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)

    entry = Gtk.Entry()
    entry.set_placeholder_text("entry")

    view = Gtk.TextView()
    view.set_wrap_mode(Gtk.WrapMode.WORD)
    buffer = view.get_buffer()

    def on_entry_changed(widget: Gtk.Entry) -> None:
        seen.append(widget.get_text())
        record("entry", widget.get_text())

    def on_buffer_changed(buf: Gtk.TextBuffer) -> None:
        text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False)
        record("view", text)

    entry.connect("changed", on_entry_changed)
    buffer.connect("changed", on_buffer_changed)

    window.connect("destroy", Gtk.main_quit)
    box.pack_start(entry, False, False, 0)
    box.pack_start(view, True, True, 0)
    window.add(box)
    window.show_all()

    # `open` is deliberate: the handle must outlive the call so the readiness file exists
    # even if the window fails to map.
    with open(args.ready, "w", encoding="utf-8") as handle:
        handle.write(str(window.get_window() is not None))
    GLib.timeout_add(200, lambda: record("tick", entry.get_text()) or True)
    Gtk.main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
