// Thin seek/volume bar. `live` emits while dragging (volume); otherwise only on release (seek).
import QtQuick

Item {
    id: sb
    property real value: 0
    property real maximum: 1
    property bool live: false
    property color fill: "#F2F0E8"
    property color knob: "#F2F0E8"
    signal moved(real v)
    readonly property bool dragging: sma.pressed
    property real dragValue: 0
    readonly property real shown: dragging ? dragValue : value
    readonly property real frac: Math.max(0, Math.min(1, shown / Math.max(1, maximum)))
    implicitHeight: 20
    function valueAt(x) { return Math.max(0, Math.min(1, x / Math.max(1, width))) * maximum }
    Rectangle {
        id: track
        anchors.verticalCenter: parent.verticalCenter
        width: parent.width
        height: (sma.containsMouse || sma.pressed) ? 6 : 4
        radius: height / 2
        color: Qt.rgba(1, 1, 1, 0.16)
        Behavior on height { NumberAnimation { duration: 110 } }
        Rectangle { height: parent.height; radius: parent.radius; color: sb.fill; width: parent.width * sb.frac }
    }
    Rectangle {
        width: 12; height: 12; radius: 6
        color: sb.knob
        anchors.verticalCenter: parent.verticalCenter
        x: track.width * sb.frac - width / 2
        opacity: (sma.containsMouse || sma.pressed) ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 110 } }
    }
    MouseArea {
        id: sma
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onPressed: function (m) { sb.dragValue = sb.valueAt(m.x); if (sb.live) sb.moved(sb.dragValue) }
        onPositionChanged: function (m) { if (pressed) { sb.dragValue = sb.valueAt(m.x); if (sb.live) sb.moved(sb.dragValue) } }
        onReleased: function (m) { sb.dragValue = sb.valueAt(m.x); sb.moved(sb.dragValue) }
        onWheel: function (w) {
            if (!sb.live) return
            var step = sb.maximum / 20
            sb.moved(Math.max(0, Math.min(sb.maximum, sb.value + (w.angleDelta.y > 0 ? step : -step))))
        }
    }
}
