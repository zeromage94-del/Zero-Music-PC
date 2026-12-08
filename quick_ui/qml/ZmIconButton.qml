// Round icon button drawn with the app's own vector icons (image://zm/icon/... or line/...).
import QtQuick

Item {
    id: ib
    property string kind: "play"
    property string family: "icon"          // "icon" (player icons) or "line" (sidebar icons)
    property color tint: "#F2F0E8"
    property color activeTint: "#D4AF37"
    property bool active: false
    property bool enabledLook: true
    property int iconSize: 18
    property string tip: ""
    property bool tipBelow: false
    property bool spinning: false
    property color hoverFill: Qt.rgba(1, 1, 1, 0.12)
    signal clicked()
    implicitWidth: iconSize + 14
    implicitHeight: implicitWidth
    width: implicitWidth
    height: implicitHeight
    opacity: enabledLook ? 1 : 0.38

    function hex(c) { return c.toString().replace("#", "").slice(-6) }

    Rectangle {
        anchors.fill: parent
        radius: width / 2
        color: !ib.enabledLook ? "transparent" : (ma.pressed ? Qt.rgba(1, 1, 1, 0.20) : (ma.containsMouse ? ib.hoverFill : "transparent"))
        Behavior on color { ColorAnimation { duration: 120 } }
    }
    Image {
        id: iconImg
        anchors.centerIn: parent
        width: ib.iconSize; height: ib.iconSize
        sourceSize: Qt.size(ib.iconSize * 2, ib.iconSize * 2)
        source: "image://zm/" + ib.family + "/" + ib.kind + "/" + ib.hex(ib.active ? ib.activeTint : ib.tint)
        smooth: true
        rotation: 0
        RotationAnimator on rotation {
            running: ib.spinning
            from: 0; to: 360; duration: 900; loops: Animation.Infinite
            onRunningChanged: if (!running) iconImg.rotation = 0
        }
    }
    scale: ma.pressed ? 0.9 : 1.0
    Behavior on scale { NumberAnimation { duration: 90 } }
    MouseArea {
        id: ma
        anchors.fill: parent
        hoverEnabled: true
        enabled: ib.enabledLook
        cursorShape: Qt.PointingHandCursor
        onClicked: ib.clicked()
    }
    ZmTip { text: ib.tip; shown: ma.containsMouse; below: ib.tipBelow }
}
