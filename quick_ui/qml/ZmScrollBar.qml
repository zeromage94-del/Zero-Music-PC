// Slim overlay scroll bar for a Flickable (no Qt Quick Controls dependency).
import QtQuick

Item {
    id: bar
    property Flickable flick
    property bool horizontal: false
    readonly property real ratio: horizontal ? flick.visibleArea.widthRatio : flick.visibleArea.heightRatio
    readonly property real pos: horizontal ? flick.visibleArea.xPosition : flick.visibleArea.yPosition
    readonly property bool needed: ratio < 0.999
    visible: needed
    width: horizontal ? flick.width : 10
    height: horizontal ? 10 : flick.height
    opacity: (flick.moving || ma.containsMouse || ma.pressed) ? 1 : 0.35
    Behavior on opacity { NumberAnimation { duration: 200 } }
    Rectangle {
        id: thumb
        readonly property real len: Math.max(28, (bar.horizontal ? bar.width : bar.height) * bar.ratio)
        readonly property real travel: (bar.horizontal ? bar.width : bar.height) - len
        x: bar.horizontal ? Math.max(0, Math.min(travel, bar.pos / Math.max(0.0001, 1 - bar.ratio) * travel)) : 3
        y: bar.horizontal ? 3 : Math.max(0, Math.min(travel, bar.pos / Math.max(0.0001, 1 - bar.ratio) * travel))
        width: bar.horizontal ? len : (ma.containsMouse || ma.pressed ? 6 : 4)
        height: bar.horizontal ? (ma.containsMouse || ma.pressed ? 6 : 4) : len
        radius: 3
        color: ma.pressed ? Qt.rgba(0.83, 0.69, 0.22, 0.9) : Qt.rgba(1, 1, 1, 0.35)
    }
    MouseArea {
        id: ma
        anchors.fill: parent
        hoverEnabled: true
        property real grab: 0
        function scrollTo(p) {
            var travel = thumb.travel
            var f = Math.max(0, Math.min(1, (p - grab) / Math.max(1, travel)))
            if (bar.horizontal) bar.flick.contentX = f * (bar.flick.contentWidth - bar.flick.width) + bar.flick.originX
            else bar.flick.contentY = f * (bar.flick.contentHeight - bar.flick.height) + bar.flick.originY
        }
        onPressed: function (m) {
            var p = bar.horizontal ? m.x : m.y
            var t0 = bar.horizontal ? thumb.x : thumb.y
            grab = (p >= t0 && p <= t0 + thumb.len) ? p - t0 : thumb.len / 2
            scrollTo(p)
        }
        onPositionChanged: function (m) { if (pressed) scrollTo(bar.horizontal ? m.x : m.y) }
    }
}
