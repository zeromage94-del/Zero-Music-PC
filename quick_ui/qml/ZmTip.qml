// Small tooltip used by the Zero Music QML bars. Shows above (or below) its parent.
import QtQuick

Rectangle {
    id: tip
    property string text: ""
    property bool shown: false
    property bool below: false
    visible: opacity > 0 && text !== ""
    opacity: shown ? 1 : 0
    Behavior on opacity { NumberAnimation { duration: 140 } }
    z: 1000
    anchors.horizontalCenter: parent.horizontalCenter
    y: below ? parent.height + 6 : -height - 6
    width: Math.min(tt.implicitWidth, 320) + 16
    height: tt.implicitHeight + 8
    radius: 6
    color: "#F01b1c1f"
    border.color: Qt.rgba(1, 1, 1, 0.14)
    Text {
        id: tt
        anchors.centerIn: parent
        width: Math.min(implicitWidth, 320)
        text: tip.text
        color: "#F2F0E8"
        font.pixelSize: 11
        wrapMode: Text.WordWrap
    }
}
