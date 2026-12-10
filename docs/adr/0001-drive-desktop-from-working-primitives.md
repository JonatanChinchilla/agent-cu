# ADR 0001 — Drive the desktop from `hyprctl`, `grim`, `wtype` and `uinput`

Date: 2026-12-10
Status: accepted

## Context

Agents on this machine need computer use. The obvious candidates are unavailable:
`orca computer` needs a running Orca runtime (absent), `xdotool` needs X11 and there is
no XWayland client on screen, and the `org.freedesktop.portal.RemoteDesktop` interface is
not exported by `xdg-desktop-portal-hyprland` on this Hyprland 0.57.2.

## Decision

Compose the four primitives that were verified to work: `hyprctl` for window truth and
focus, `grim` for pixels, `wtype` for the keyboard, `/dev/uinput` through `python-evdev`
for the pointer. AT-SPI is used opportunistically for GTK trees and element actions.
OCR with tesseract covers windows with no tree.

## Consequences

- No new system packages, no root, no long-running daemon.
- Every capability can disappear independently, so `cu doctor` is a first-class verb and
  each command fails with a message naming the missing capability.
- Pointer control is closed-loop against `hyprctl cursorpos`, which costs 4–10 IPC
  round trips per click but survives libinput acceleration.
- We accept GTK-only element trees. Anything Electron, Qt or terminal falls back to
  geometry plus OCR.