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


# --- story 15: type then submit in one call -------------------------------


def test_type_with_submit_presses_the_key_in_the_same_call(desktop):
    result = desktop["session"].type_text("SELECT 1", window="class:herdr-app", submit=True)
    assert desktop["keyboard"].typed == ["SELECT 1"]
    # the submit key goes out through the same Session call, so a focus change
    # cannot land between the two process launches
    assert desktop["keyboard"].pressed == ["Return"]
    assert result["keys"] == ["Return"]


def test_type_without_submit_presses_nothing(desktop):
    result = desktop["session"].type_text("hello")
    assert desktop["keyboard"].pressed == []
    assert result["keys"] == []


def test_type_with_a_custom_submit_key(desktop):
    desktop["session"].type_text("go", submit=True, submit_key="ctrl+Return")
    assert desktop["keyboard"].chords == [(("ctrl",), "Return")]


# --- AT-SPI element paths -------------------------------------------------
#
# Regression for the Codex QA finding of 2026-12-10: `_node_at` skipped every
# path component equal to "0", so `0/0` resolved to the application root and
# `0/0/1` resolved to the root's child 1. `cu click --element 0/0` therefore
# acted on the wrong node whenever a widget sat at index zero.


class _Node:
    """An AT-SPI-shaped node: named children, an action, no bus."""

    def __init__(self, name, children=(), actions=()) -> None:
        self.name = name
        self._children = list(children)
        self._actions = list(actions)
        self.activated: list[int] = []

    def get_name(self):
        return self.name

    def get_child_count(self):
        return len(self._children)

    def get_child_at_index(self, index):
        if 0 <= index < len(self._children):
            return self._children[index]
        return None

    def get_role_name(self):
        return "push button" if self._actions else "panel"

    def get_process_id(self):
        return 4242

    def get_action_iface(self):
        node = self

        class _Action:
            n_actions = len(node._actions)

            def get_action_name(self, index):
                return node._actions[index]

            def do_action(self, index):
                node.activated.append(index)

        return _Action() if self._actions else None


class _FakeAtspi:
    def __init__(self, desktop) -> None:
        self._desktop = desktop
        class _Coord:
            SCREEN = 0
        self.CoordType = _Coord

    def get_desktop(self, index):
        return self._desktop


def _tree_with_zero_index(monkeypatch):
    """root -> child 0 -> grandchild 0 (the one an element click must reach)."""
    from agentcu import tree as tree_mod

    grandchild = _Node("deep", actions=("click",))
    child0 = _Node("first", children=[grandchild])
    sibling1 = _Node("second", actions=("click",))
    root = _Node("app", children=[child0, sibling1])
    adapter = tree_mod.AtspiTree()
    monkeypatch.setattr(tree_mod.AtspiTree, "atspi", property(lambda self: _FakeAtspi(root)))
    monkeypatch.setattr(
        tree_mod.AtspiTree, "_application_for", lambda self, window: root
    )
    return adapter, grandchild, sibling1


def test_element_path_with_a_zero_resolves_into_child_zero(monkeypatch):
    adapter, grandchild, _sibling = _tree_with_zero_index(monkeypatch)
    node = adapter._node_at(object(), "0/0/0")
    assert node is grandchild, "0/0/0 must descend twice, not land on the root"


def test_element_path_zero_zero_is_not_the_root(monkeypatch):
    adapter, grandchild, sibling = _tree_with_zero_index(monkeypatch)
    node = adapter._node_at(object(), "0/0")
    assert node is not sibling
    assert node.get_name() == "first"


def test_invoking_a_nested_zero_path_acts_on_the_right_node(monkeypatch):
    adapter, grandchild, _sibling = _tree_with_zero_index(monkeypatch)
    adapter.invoke(object(), "0/0/0", "click")
    assert grandchild.activated == [0]


def test_a_bare_number_path_is_rejected(monkeypatch):
    adapter, _g, _s = _tree_with_zero_index(monkeypatch)
    with pytest.raises(MissingCapability):
        adapter._node_at(object(), "1")


def test_a_non_numeric_component_is_rejected(monkeypatch):
    adapter, _g, _s = _tree_with_zero_index(monkeypatch)
    with pytest.raises(MissingCapability):
        adapter._node_at(object(), "0/button")
