import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// A bar marker for the agent computer-use driver (`cu`).
//
// The widget runs `cu doctor --json` on a timer and paints one glyph:
//   foreground  every capability this desktop has is live
//   urgent      a capability the driver claims to have is missing, or cu failed
//   dim         `cu` is not on PATH (nothing to report)
//
// Left click opens a card with the report; the card is read-only text, so the
// driver stays the only thing that can change state. See docs/omarchy-plugin.md.
//
// Three failure shapes are distinct, because they need different actions from the
// human, and the first version of this widget conflated all three into "not
// installed" (Codex QA finding on 2026-12-10):
//   absent   — `command -v cu` found nothing: install the driver.
//   failed   — `cu` exists and exited non-zero or printed malformed JSON: the
//              driver is broken; run it in a terminal to see why.
//   stale    — the process did not finish within `timeoutSec`: doctor is hung.
//   missing  — doctor ran and said a capability is missing: a package or a
//              permission is missing, the driver itself is fine.
BarWidget {
  id: root
  moduleName: "dev_ia.agent-cu"
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  // "ok" | "degraded" | "missing" | "absent" | "failed" | "stale" | "loading"
  readonly property string status: {
    if (!report.available) return "absent"
    if (report.stale) return "stale"
    if (!report.loaded) return "loading"
    if (report.failed) return "failed"
    return report.healthy ? "ok" : "missing"
  }
  readonly property bool alarming: status === "missing" || status === "failed" || status === "stale"
  readonly property bool ready: status === "ok"
  readonly property string glyph: {
    if (status === "absent") return "\u{F167A}"   // md-robot_outline
    if (status === "loading") return "\u{F06A9}"  // md-robot
    if (status === "missing") return "\u{F0CFD}"  // md-cursor_default_click
    if (status === "failed" || status === "stale") return "\u{F071}"  // md-alert
    return "\u{F06A9}"                            // md-robot
  }
  readonly property string label: root.showText ? " " + report.shortSummary : ""

  // Bound to the widget setting, but a plain property so `omarchy agent look plugin
  // --set showText=true` can flip it for a preview.
  property bool showText: root.setting("showText", false)
  property int refreshIntervalSec: Math.max(15, Number(root.setting("refreshIntervalSec", 300)))
  // `cu doctor` is cheap, but a hung probe must not leave a spinner on the bar
  // forever. Derived from the refresh interval so it can be preview-tuned too.
  property int timeoutSec: Math.max(5, Math.min(60, Math.round(root.refreshIntervalSec / 4)))

  function refresh() { report.refresh() }

  onBarChanged: {
    if (bar) refresh()
  }
  Component.onCompleted: interval.restart()

  Timer {
    id: interval
    interval: root.refreshIntervalSec * 1000
    repeat: true
    running: true
    onTriggered: report.refresh()
  }

  Process {
    id: report
    // `available` is decided by an explicit `command -v` run, not by doctor's exit
    // status, so a broken doctor is never read as a missing binary.
    property bool available: false
    property bool loaded: false
    property bool failed: false
    property bool stale: false
    property bool healthy: false
    property int okCount: 0
    property int degradedCount: 0
    property int missingCount: 0
    property string shortSummary: ""

    function refresh() {
      if (!available) { interval.stop(); return }
      report.stale = false
      if (!running) running = true
    }

    // The sentinel is produced only by the explicit presence check; doctor's own
    // output is left untouched so its exit status can be judged.
    command: ["sh", "-lc",
      "command -v cu >/dev/null 2>&1 || { echo '__absent__'; exit 0; }; " +
      "command -v timeout >/dev/null 2>&1 && exec timeout " + root.timeoutSec + " cu doctor --json " +
      "|| exec cu doctor --json"]
    stdinEnabled: false

    onExited: function(exitCode, exitStatus) {
      // A hit timeout kills with SIGTERM (or SIGKILL); `timeout` itself reports 124.
      if (exitCode === 124 || exitCode === 137) {
        report.stale = true
        report.loaded = true
        report.failed = false
        report.shortSummary = "hung"
      } else if (exitCode !== 0) {
        report.stale = false
        report.loaded = true
        report.failed = true
        report.shortSummary = "error"
      }
    }

    stdout: StdioCollector {
      onStreamFinished: {
        var payload = String(text || "").trim()
        if (payload === "__absent__") {
          report.available = false
          report.loaded = true
          report.healthy = false
          report.failed = false
          report.stale = false
          report.shortSummary = ""
          interval.stop()
          return
        }
        report.available = true
        var data
        try { data = JSON.parse(payload) } catch (e) {
          report.loaded = true
          report.failed = true
          report.shortSummary = "bad output"
          return
        }
        var rows = (data && data.capabilities) || []
        var ok = 0, deg = 0, miss = 0
        for (var i = 0; i < rows.length; i++) {
          var state = rows[i].state
          if (state === "ok") ok++
          else if (state === "degraded") deg++
          else if (state === "missing") miss++
        }
        report.okCount = ok
        report.degradedCount = deg
        report.missingCount = miss
        report.healthy = !!data.healthy
        report.loaded = true
        report.failed = false
        report.stale = false
        report.shortSummary = miss > 0 ? (miss + " missing") : "ready"
      }
    }
  }

  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: root.glyph + root.label
    active: root.alarming
    tooltipText: {
      if (root.status === "absent") return "agent computer-use: cu not installed"
      if (root.status === "loading") return "agent computer-use: checking…"
      if (root.status === "stale") return "agent computer-use: cu doctor is hung"
      if (root.status === "failed") return "agent computer-use: cu doctor failed — see the card"
      var head = root.ready ? "agent computer-use: ready"
                            : "agent computer-use: " + report.missingCount + " capability missing"
      return head + "  (" + report.okCount + " ok, " + report.degradedCount + " degraded)"
    }
    onPressed: function(mouseButton) {
      if (mouseButton === Qt.LeftButton) {
        root.popupOpen = !root.popupOpen
        if (root.popupOpen) report.refresh()
      }
    }
  }

  // The card is mounted once; `open` decides whether it is on screen. Making it
  // conditional would rebuild the whole tree on every click for no gain.
  property bool popupOpen: false
  function close() { popupOpen = false }

  PopupCard {
    id: popup
    anchorItem: root
    bar: root.bar
    owner: root
    open: root.popupOpen
    contentWidth: popup.fittedContentWidth(Style.space(360))
    contentHeight: popup.fittedContentHeight(column.implicitHeight)

    Column {
      id: column
      width: parent.width
      spacing: Style.space(8)

      Text {
        width: parent.width
        textFormat: Text.PlainText
        text: root.status === "absent"  ? "cu is not installed"
            : root.status === "stale"   ? "cu doctor is hung"
            : root.status === "failed"  ? "cu doctor failed"
            : root.status === "loading" ? "checking the driver…"
            : root.ready                ? "computer-use driver is ready"
                                        : "computer-use driver is degraded"
        color: Commons.Color.popups.text
        font.family: Style.font.family
        font.pixelSize: Style.font.subtitle
        font.bold: true
        wrapMode: Text.Wrap
      }

      Text {
        width: parent.width
        visible: root.status !== "absent"
        textFormat: Text.PlainText
        text: report.okCount + " ok · " + report.degradedCount + " degraded · "
              + report.missingCount + " missing"
        color: Commons.Color.popups.text
        opacity: 0.7
        font.family: Style.font.family
        font.pixelSize: Style.font.body
        wrapMode: Text.Wrap
      }

      Text {
        width: parent.width
        textFormat: Text.PlainText
        text: root.status === "absent" ? "Install it from ~/Projects/agent-cu with ./scripts/install.sh."
            : root.status === "stale"  ? "The probe did not answer within " + root.timeoutSec
                                         + "s. Run `cu doctor` in a terminal to see where it blocks."
            : root.status === "failed" ? "`cu doctor` exited non-zero or printed malformed JSON. "
                                         + "Run it in a terminal for the traceback."
                                       : "Run `cu doctor` in a terminal for the evidence and the fix line. "
                                         + "`cu shot`, `cu click`, `cu type` and `cu read` drive the desktop."
        color: Commons.Color.popups.text
        opacity: 0.7
        font.family: Style.font.family
        font.pixelSize: Style.font.body
        wrapMode: Text.Wrap
      }
    }
  }
}
