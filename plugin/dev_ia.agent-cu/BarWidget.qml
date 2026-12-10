import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// A bar marker for the agent computer-use driver (`cu`).
//
// The widget runs `cu doctor --json` on a timer and paints one glyph:
//   green/foreground  every capability this desktop has is live
//   urgent            a capability the driver claims to have is missing
//   dim               `cu` is not on PATH (nothing to report)
//
// Left click opens a card with the report; the card is read-only text, so the
// driver stays the only thing that can change state. See docs/omarchy-plugin.md.
BarWidget {
  id: root
  moduleName: "dev_ia.agent-cu"
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  // "ok" | "degraded" | "missing" | "absent" | "loading"
  readonly property string status: {
    if (!report.available) return "absent"
    if (!report.loaded) return "loading"
    return report.healthy ? "ok" : "missing"
  }
  readonly property bool alarming: status === "missing"
  readonly property bool ready: status === "ok"
  readonly property string glyph: {
    if (status === "absent") return "\u{F167A}"   // md-robot_outline
    if (status === "loading") return "\u{F06A9}"  // md-robot
    if (status === "missing") return "\u{F0CFD}"  // md-cursor_default_click
    return "\u{F06A9}"                            // md-robot
  }
  readonly property string label: root.showText ? " " + report.shortSummary : ""

  // Bound to the widget setting, but a plain property so `omarchy agent look plugin
  // --set showText=true` can flip it for a preview.
  property bool showText: root.setting("showText", false)
  property int refreshIntervalSec: Math.max(15, Number(root.setting("refreshIntervalSec", 300)))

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
    property bool available: true
    property bool loaded: false
    property bool healthy: false
    property int okCount: 0
    property int degradedCount: 0
    property int missingCount: 0
    property string shortSummary: ""

    function refresh() {
      if (!report.available) { interval.stop(); return }
      if (!running) running = true
    }

    command: ["sh", "-lc", "command -v cu >/dev/null 2>&1 && cu doctor --json || echo '__absent__'"]
    stdinEnabled: false

    stdout: StdioCollector {
      onStreamFinished: {
        var payload = String(text || "").trim()
        if (payload === "__absent__" || payload === "") {
          report.available = false
          report.loaded = true
          report.healthy = false
          report.shortSummary = ""
          interval.stop()
          return
        }
        var data
        try { data = JSON.parse(payload) } catch (e) { return }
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
        report.available = true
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
        text: root.status === "absent"     ? "cu is not installed"
            : root.status === "loading"    ? "checking the driver…"
            : root.ready                   ? "computer-use driver is ready"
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
        visible: root.status !== "absent"
        textFormat: Text.PlainText
        text: "Run `cu doctor` in a terminal for the evidence and the fix line. "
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
