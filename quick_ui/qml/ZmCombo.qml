// Drop-down list (no Qt Quick Controls dependency). The list opens over the whole view.
import QtQuick

Rectangle {
    id: combo
    property var items: []
    property int currentIndex: -1
    property string text: currentIndex >= 0 && currentIndex < items.length ? items[currentIndex] : ""
    property string tip: ""
    signal activated(int index)
    implicitHeight: 32
    implicitWidth: Math.min(320, Math.max(120, label.implicitWidth + 46))
    radius: 10
    color: ma.containsMouse || popup.visible ? Qt.rgba(1, 1, 1, 0.12) : Qt.rgba(1, 1, 1, 0.07)
    border.color: popup.visible ? Qt.rgba(0.83, 0.69, 0.22, 0.6) : Qt.rgba(1, 1, 1, 0.12)
    opacity: enabled ? 1 : 0.45
    Text {
        id: label
        anchors.left: parent.left; anchors.leftMargin: 12
        anchors.right: arrow.left; anchors.rightMargin: 6
        anchors.verticalCenter: parent.verticalCenter
        text: combo.text
        color: "#F2F0E8"; font.pixelSize: 12
        elide: Text.ElideRight
    }
    Image {
        id: arrow
        anchors.right: parent.right; anchors.rightMargin: 10
        anchors.verticalCenter: parent.verticalCenter
        width: 12; height: 12; sourceSize: Qt.size(24, 24)
        rotation: popup.visible ? -90 : 90
        source: "image://zm/icon/chevron_right/a9a69d"
        Behavior on rotation { NumberAnimation { duration: 140 } }
    }
    MouseArea {
        id: ma
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: popup.visible ? popup.close() : popup.open()
    }
    ZmTip { text: combo.tip; shown: ma.containsMouse && !popup.visible; below: true }

    Item {   // full-view layer: click outside closes
        id: popup
        visible: false
        z: 10000
        function open() {
            var top = combo.Window.window ? combo.Window.window.contentItem : combo.parent
            parent = top
            anchors.fill = top
            var p = combo.mapToItem(top, 0, combo.height + 4)
            var h = Math.min(list.contentHeight + 8, 320)
            box.x = Math.min(p.x, top.width - box.width - 4)
            box.y = (p.y + h > top.height) ? Math.max(4, p.y - combo.height - 8 - h) : p.y
            box.height = h
            visible = true
            list.positionViewAtIndex(Math.max(0, combo.currentIndex), ListView.Contain)
        }
        function close() { visible = false }
        MouseArea { anchors.fill: parent; onClicked: popup.close(); onWheel: function (w) { w.accepted = true } }
        Rectangle {
            id: box
            width: Math.max(combo.width, 200)
            radius: 10
            color: "#F21a191d"
            border.color: Qt.rgba(1, 1, 1, 0.14)
            ListView {
                id: list
                anchors.fill: parent
                anchors.margins: 4
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                model: combo.items
                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    width: list.width
                    height: 30
                    radius: 7
                    color: itMa.containsMouse ? Qt.rgba(1, 1, 1, 0.10) : (index === combo.currentIndex ? Qt.rgba(0.83, 0.69, 0.22, 0.14) : "transparent")
                    Text {
                        anchors.left: parent.left; anchors.leftMargin: 10
                        anchors.right: parent.right; anchors.rightMargin: 10
                        anchors.verticalCenter: parent.verticalCenter
                        text: parent.modelData
                        color: parent.index === combo.currentIndex ? "#D4AF37" : "#F2F0E8"
                        font.pixelSize: 12
                        elide: Text.ElideRight
                    }
                    MouseArea {
                        id: itMa
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: { popup.close(); combo.activated(parent.index) }
                    }
                }
            }
        }
    }
}
