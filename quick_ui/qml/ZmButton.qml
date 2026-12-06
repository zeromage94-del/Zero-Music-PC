// Text pill button (glass or gold "primary"), optionally with a leading icon.
import QtQuick

Rectangle {
    id: b
    property string text: ""
    property string kind: ""                // optional icon kind (player icons)
    property bool primary: false
    property bool checked: false
    property string tip: ""
    property bool tipBelow: false
    property int fontSize: 12
    signal clicked()
    function hex(c) { return c.toString().replace("#", "").slice(-6) }
    readonly property color fg: primary ? "#141414" : (checked ? "#D4AF37" : "#F2F0E8")
    implicitHeight: 32
    implicitWidth: row.implicitWidth + 26
    radius: height / 2
    color: primary ? (ma.pressed ? "#B8962E" : (ma.containsMouse ? "#E2C04A" : "#D4AF37"))
                   : (ma.pressed ? Qt.rgba(1, 1, 1, 0.20) : (ma.containsMouse ? Qt.rgba(1, 1, 1, 0.14)
                      : (checked ? Qt.rgba(0.83, 0.69, 0.22, 0.16) : Qt.rgba(1, 1, 1, 0.07))))
    border.color: primary ? "transparent" : (checked ? Qt.rgba(0.83, 0.69, 0.22, 0.55) : Qt.rgba(1, 1, 1, 0.12))
    border.width: 1
    Behavior on color { ColorAnimation { duration: 120 } }
    opacity: enabled ? 1 : 0.45
    scale: ma.pressed ? 0.96 : 1
    Behavior on scale { NumberAnimation { duration: 90 } }
    Row {
        id: row
        anchors.centerIn: parent
        spacing: 6
        Image {
            visible: b.kind !== ""
            anchors.verticalCenter: parent.verticalCenter
            width: 15; height: 15
            sourceSize: Qt.size(30, 30)
            source: b.kind !== "" ? "image://zm/icon/" + b.kind + "/" + b.hex(b.fg) : ""
        }
        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: b.text
            color: b.fg
            font.pixelSize: b.fontSize
            font.weight: b.primary ? Font.DemiBold : Font.Medium
            elide: Text.ElideRight
        }
    }
    MouseArea {
        id: ma
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: b.clicked()
    }
    ZmTip { text: b.tip; shown: ma.containsMouse; below: b.tipBelow }
}
