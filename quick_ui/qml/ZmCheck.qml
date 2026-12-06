// Check box with a label.
import QtQuick

Item {
    id: chk
    property bool checked: false
    property string text: ""
    property string tip: ""
    signal toggled()
    implicitHeight: Math.max(22, lbl.implicitHeight + 4)
    implicitWidth: 28 + lbl.implicitWidth
    opacity: enabled ? 1 : 0.45
    Rectangle {
        id: box
        width: 18; height: 18; radius: 5
        anchors.verticalCenter: parent.verticalCenter
        color: chk.checked ? "#D4AF37" : (ma.containsMouse ? Qt.rgba(1, 1, 1, 0.10) : "transparent")
        border.color: chk.checked ? "#D4AF37" : Qt.rgba(1, 1, 1, 0.32)
        Behavior on color { ColorAnimation { duration: 120 } }
        Image { anchors.centerIn: parent; width: 12; height: 12; sourceSize: Qt.size(24, 24)
                visible: chk.checked; source: "image://zm/icon/check/141414" }
    }
    Text {
        id: lbl
        anchors.left: box.right; anchors.leftMargin: 10
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        text: chk.text
        color: "#E6E3DA"; font.pixelSize: 13
        wrapMode: Text.WordWrap
    }
    MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onClicked: chk.toggled() }
    ZmTip { text: chk.tip; shown: ma.containsMouse; below: true }
}
