// Virtualized table over a mirrored QTableWidget ({rows, headers, current}).
// Click selects the same row in the classic table; double click = its double click.
import QtQuick
import QtQuick.Layouts

Item {
    id: tbl
    property var rows: []
    property var headers: []
    property int current: -1
    property var weights: []          // relative column widths (0 = hide the column)
    property int rowHeight: 40
    property bool showIcon: false
    property int primary: 0           // emphasized column (title)
    signal rowClicked(int row)
    signal rowActivated(int row)
    signal rowChecked(int row)
    // keep the scroll position when the rows are refreshed (call hold() just before)
    property real _y: 0
    property bool _hold: false
    function hold() { _y = list.contentY; _hold = true }
    onRowsChanged: {
        if (_hold) {
            _hold = false
            var y = _y
            Qt.callLater(function () { list.contentY = Math.min(y, Math.max(0, list.contentHeight - list.height)) })
        }
    }
    function weight(c) { return c < weights.length ? weights[c] : 1 }

    Rectangle {
        id: head
        width: parent.width
        height: 30
        color: "transparent"
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 12; anchors.rightMargin: 22
            spacing: 12
            Item { visible: tbl.showIcon; Layout.preferredWidth: 30 }
            Repeater {
                model: tbl.headers
                delegate: Text {
                    required property var modelData
                    required property int index
                    visible: tbl.weight(index) > 0
                    Layout.fillWidth: true
                    Layout.preferredWidth: tbl.weight(index) * 100
                    text: String(modelData).toUpperCase()
                    color: "#77746c"; font.pixelSize: 10; font.letterSpacing: 1; font.weight: Font.DemiBold
                    elide: Text.ElideRight
                }
            }
        }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Qt.rgba(1, 1, 1, 0.07) }
    }
    ListView {
        id: list
        anchors.top: head.bottom
        anchors.topMargin: 4
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.rightMargin: 12
        anchors.bottom: parent.bottom
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        flickDeceleration: 4000
        maximumFlickVelocity: 3500
        cacheBuffer: 400
        model: tbl.rows
        delegate: Rectangle {
            id: r
            required property var modelData
            required property int index
            readonly property bool isCurrent: modelData.row === tbl.current
            width: list.width
            height: tbl.rowHeight
            radius: 8
            color: isCurrent ? Qt.rgba(0.83, 0.69, 0.22, 0.13)
                             : (rma.containsMouse ? Qt.rgba(1, 1, 1, 0.05) : (index % 2 ? Qt.rgba(1, 1, 1, 0.018) : "transparent"))
            MouseArea {
                id: rma
                anchors.fill: parent
                hoverEnabled: true
                onClicked: tbl.rowClicked(r.modelData.row)
                onDoubleClicked: tbl.rowActivated(r.modelData.row)
            }
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 12; anchors.rightMargin: 10
                spacing: 12
                Item {
                    visible: tbl.showIcon
                    Layout.preferredWidth: 30; Layout.preferredHeight: 30
                    Rectangle { anchors.fill: parent; radius: 5; color: "#1b1a1e" }
                    Image { anchors.fill: parent; source: r.modelData.icon || ""; sourceSize: Qt.size(60, 60)
                            fillMode: Image.PreserveAspectCrop }
                }
                Repeater {
                    model: r.modelData.cells || []
                    delegate: Item {
                        required property var modelData
                        required property int index
                        visible: tbl.weight(index) > 0
                        Layout.fillWidth: true
                        Layout.preferredWidth: tbl.weight(index) * 100
                        Layout.fillHeight: true
                        Rectangle {   // first column check box (when the classic item is checkable)
                            visible: index === 0 && r.modelData.checkable
                            width: 16; height: 16; radius: 4
                            anchors.verticalCenter: parent.verticalCenter
                            color: r.modelData.checked ? "#D4AF37" : "transparent"
                            border.color: r.modelData.checked ? "#D4AF37" : Qt.rgba(1, 1, 1, 0.3)
                            Image { anchors.centerIn: parent; width: 11; height: 11; sourceSize: Qt.size(22, 22)
                                    visible: r.modelData.checked; source: "image://zm/icon/check/141414" }
                            MouseArea { anchors.fill: parent; anchors.margins: -5; cursorShape: Qt.PointingHandCursor
                                        onClicked: tbl.rowChecked(r.modelData.row) }
                        }
                        Text {
                            anchors.left: parent.left
                            anchors.leftMargin: index === 0 && r.modelData.checkable ? 24 : 0
                            anchors.right: parent.right
                            anchors.verticalCenter: parent.verticalCenter
                            text: parent.modelData
                            color: index === tbl.primary ? (r.isCurrent ? "#D4AF37" : "#F2F0E8") : "#B8B5AC"
                            font.pixelSize: index === tbl.primary ? 13 : 12
                            font.weight: index === tbl.primary ? Font.Medium : Font.Normal
                            elide: Text.ElideRight
                        }
                    }
                }
            }
        }
    }
    ZmScrollBar { flick: list; anchors.right: parent.right; anchors.top: list.top }
}
