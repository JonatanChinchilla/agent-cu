"""Keyboard, tree and read: the verbs that write into or inspect one window."""

from __future__ import annotations

from pathlib import Path

import pytest

from agentcu.errors import MissingCapability


def test_type_writes_literal_text(desktop):
    desktop["session"].type_text("hello world")
    assert desktop["keyboard"].typed == ["hello world"]


def test_type_can_focus_first(desktop):
    desktop["session"].type_text("hi", window="class:herdr-app")
    assert desktop["hypr"].focus_calls == ["0x556e2d6a4100"]


def test_key_presses_named_keys(desktop):
    desktop["session"].key(["Return", "Escape"])
    assert desktop["keyboard"].pressed == ["Return", "Escape"]


def test_key_sends_chords(desktop):
    desktop["session"].key(["ctrl+shift+c"])
    assert desktop["keyboard"].chords == [(("ctrl", "shift"), "c")]


def test_tree_returns_elements_with_paths(desktop):
    window, elements = desktop["session"].tree_of("class:herdr-app")
    assert window.class_ == "herdr-app"
    assert [e.path for e in elements] == ["0", "0/0", "0/1"]
    assert elements[1].actions == ("click",)
    assert elements[2].editable is True


def test_tree_of_active_window_by_default(desktop):
    window, _ = desktop["session"].tree_of("active")
    assert window.class_ == "chromium"


def test_set_element_text_reaches_the_editable_element(desktop):
    desktop["session"].set_element_text("class:herdr-app", "0/1", "import os")
    assert desktop["tree"].texts == [("0x556e2d6a4100", "0/1", "import os")]


def test_read_ocrs_a_shot_of_the_window(desktop):
    result = desktop["session"].read(window="class:herdr-app")
    assert result["text"].startswith("Sleeping (Lofi)")
    assert result["shot"]["geometry"]["width"] == 1296


def test_read_defaults_to_the_active_window(desktop):
    result = desktop["session"].read()
    assert result["window"] == "0x556e2e8b65e0"


def test_read_with_boxes_includes_word_positions(desktop):
    result = desktop["session"].read(window="class:herdr-app", with_boxes=True)
    assert result["words"][0]["text"] == "Play"


def test_read_without_an_active_window_is_capability_missing(desktop):
    desktop["hypr"]._active_address = "0xnothing"
    with pytest.raises(MissingCapability):
        desktop["session"].read()
