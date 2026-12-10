"""Window addressing, at the Session seam: what a caller actually experiences."""

from __future__ import annotations

import pytest

from agentcu.errors import AmbiguousQuery, WindowNotFound


def test_windows_hides_unmapped_windows(desktop):
    addresses = [w.address for w in desktop["session"].windows()]
    assert "0x556e0000dead" not in addresses
    assert len(addresses) == 3


def test_find_by_exact_address(desktop):
    window = desktop["session"].find("address:0x556e2d6a4100")
    assert window.class_ == "herdr-app"


def test_find_by_address_without_0x_prefix(desktop):
    window = desktop["session"].find("address:556e2d6a4100")
    assert window.class_ == "herdr-app"


def test_find_by_bare_hex_address(desktop):
    # `cu windows` prints bare addresses; pasting one back must work without an `address:` prefix
    window = desktop["session"].find("0x556e2d6a4100")
    assert window.class_ == "herdr-app"


def test_find_by_class_regex(desktop):
    assert desktop["session"].find("class:^herdr-").class_ == "herdr-app"


def test_find_by_title_regex_is_anchored_by_the_caller(desktop):
    window = desktop["session"].find("title:^Herdr$")
    assert window.address == "0x556e2d6a4100"


def test_bare_query_prefers_title_over_class(desktop):
    # "chromium" appears in both the class and the title; the class level is never reached
    # because the title level already wins with exactly one match.
    window = desktop["session"].find("chromium")
    assert window.class_ == "chromium"


def test_bare_query_falls_back_to_class(desktop):
    window = desktop["session"].find("cliamp")
    assert window.class_ == "org.omarchy.cliamp"


def test_active_resolves_to_the_focused_window(desktop):
    assert desktop["session"].find("active").class_ == "chromium"


def test_ambiguous_query_lists_addresses(desktop):
    with pytest.raises(AmbiguousQuery) as caught:
        desktop["session"].find("e")
    message = str(caught.value)
    assert "matches" in message
    assert "address:0x" in message
    assert len(caught.value.candidates) > 1


def test_missing_window_says_so(desktop):
    with pytest.raises(WindowNotFound):
        desktop["session"].find("title:^nothing like this$")


def test_focus_uses_the_repl_path(desktop):
    desktop["session"].focus("class:herdr-app")
    assert desktop["hypr"].focus_calls == ["0x556e2d6a4100"]
    assert desktop["hypr"].repl_scripts == [
        'hl.dispatch(hl.dsp.focus({window = "address:0x556e2d6a4100"}))'
    ]


def test_focus_changes_what_active_means(desktop):
    desktop["session"].focus("class:herdr-app")
    assert desktop["session"].find("active").class_ == "herdr-app"
