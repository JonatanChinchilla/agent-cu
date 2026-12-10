"""Captured Hyprland output used as the independent source of truth in tests.

Equivalent to `hyprctl clients -j` on this machine on 2026-12-10 (three real windows,
trimmed to the fields the driver reads), and `hyprctl monitors -j` for DP-1 at scale 1.6.
"""

CLIENTS_JSON = """[
  {
    "address": "0x556e2e8b65e0",
    "class": "chromium",
    "title": "(76) Lo probe todo - Chromium",
    "pid": 3344,
    "at": [339, 94],
    "size": [1169, 1126],
    "workspace": {"id": 2, "name": "2"},
    "monitor": 1,
    "xwayland": false,
    "mapped": true,
    "focusHistoryID": 0
  },
  {
    "address": "0x556e2d6a4100",
    "class": "herdr-app",
    "title": "Herdr",
    "pid": 139904,
    "at": [312, 287],
    "size": [1296, 958],
    "workspace": {"id": 1, "name": "1"},
    "monitor": 1,
    "xwayland": false,
    "mapped": true,
    "focusHistoryID": 1
  },
  {
    "address": "0x556e2e308d40",
    "class": "org.omarchy.cliamp",
    "title": "Sleeping (Lofi) - Benjamin Lee | cliamp",
    "pid": 150377,
    "at": [415, 172],
    "size": [1169, 1084],
    "workspace": {"id": 2, "name": "2"},
    "monitor": 1,
    "xwayland": false,
    "mapped": true,
    "focusHistoryID": 2
  },
  {
    "address": "0x556e0000dead",
    "class": "ghost",
    "title": "unmapped",
    "pid": 999,
    "at": [0, 0],
    "size": [10, 10],
    "workspace": {"id": 1, "name": "1"},
    "monitor": 1,
    "xwayland": false,
    "mapped": false,
    "focusHistoryID": 9
  }
]"""

ACTIVE_WINDOW_JSON = """{
  "address": "0x556e2e8b65e0",
  "class": "chromium",
  "title": "(76) Lo probe todo - Chromium",
  "pid": 3344,
  "at": [339, 94],
  "size": [1169, 1126],
  "workspace": {"id": 2, "name": "2"},
  "monitor": 1,
  "xwayland": false,
  "mapped": true,
  "focusHistoryID": 0
}"""

MONITORS_JSON = """[
  {
    "name": "DP-1",
    "id": 1,
    "x": 0,
    "y": 0,
    "width": 3840,
    "height": 2160,
    "scale": 1.6,
    "focused": true,
    "activeWorkspace": {"id": 2, "name": "2"}
  }
]"""

CURSORPOS = "669, 409"
