// One node of a mirrored classic form (see quick_ui/form.py): a row, column, grid, flow,
// card or a leaf control. Leaf controls read `page.state[id]` and act through the real widget.
import QtQuick
import QtQuick.Layouts

Loader {
    id: nd
    property var node: ({})
    readonly property string t: node && node.t ? node.t : ""
    readonly property var s: (node && node.id) ? (page.state[node.id] || ({})) : ({})
    readonly property bool container: t === "h" || t === "v" || t === "grid" || t === "flow"
                                      || t === "stretch" || t === "space"
    // own flag (QML's `visible` also depends on the parent, which would loop through Child)
    readonly property bool shown: container ? true : s.visible !== false
    visible: shown
    readonly property bool fillsWidth: t === "line" || t === "combo" || t === "table" || t === "text"
                                       || t === "list" || t === "progress" || t === "slider" || t === "card"
                                       || t === "box" || t === "v" || t === "h" || t === "flow" || t === "grid" || t === "stretch"
                                       || (t === "label" && !!node.wrap) || (node && node.stretch > 0)
    readonly property bool fillsHeight: t === "table" || t === "list" || (t === "text" && !!node.readOnly)

    function roleColor(role) {
        if (role === "headline") return "#ffffff"
        if (role === "sub") return "#A9A69D"
        if (role === "sectionhdr") return Qt.rgba(1, 1, 1, 0.45)
        return "#E6E3DA"
    }

    sourceComponent: {
        switch (t) {
        case "h": return rowC
        case "v": return colC
        case "grid": return gridC
        case "flow": return flowC
        case "card": return cardC
        case "box": return boxC
        case "stretch": return stretchC
        case "space": return spaceC
        case "label": return labelC
        case "button": return buttonC
        case "check": return checkC
        case "combo": return comboC
        case "line": return lineC
        case "text": return textC
        case "table": return tableC
        case "list": return listC
        case "progress": return progressC
        case "slider": return sliderC
        case "spin": return lineC
        }
        return null
    }

    // child wrapper: loads a nested ZmNode and carries its Layout hints
    component Child: Loader {
        id: ch
        required property var modelData
        readonly property var n: modelData && modelData.node ? modelData.node : modelData
        visible: status === Loader.Ready && item.shown
        Layout.fillWidth: status === Loader.Ready && item.fillsWidth
        Layout.fillHeight: status === Loader.Ready && (item.fillsHeight || (n.stretch > 0 && n.t !== "label"))
        Layout.minimumHeight: status === Loader.Ready && item.fillsHeight ? 180 : -1
        // fixed / maximum sizes of the classic widget (e.g. the 300px details panel)
        Layout.preferredWidth: n.fixW !== undefined ? n.fixW : -1
        Layout.maximumWidth: n.maxW !== undefined ? n.maxW : Number.POSITIVE_INFINITY
        Layout.maximumHeight: n.maxH !== undefined && n.t !== "label" ? Math.max(n.maxH, 24) : Number.POSITIVE_INFINITY
        Layout.row: modelData.row !== undefined ? modelData.row : 0
        Layout.column: modelData.col !== undefined ? modelData.col : 0
        Layout.rowSpan: modelData.rowSpan || 1
        Layout.columnSpan: modelData.colSpan || 1
        Layout.alignment: Qt.AlignVCenter
        Component.onCompleted: setSource(Qt.resolvedUrl("ZmNode.qml"), { node: n })
    }

    Component { id: rowC
        RowLayout { spacing: 10; Repeater { model: nd.node.kids || []; delegate: Child {} } } }
    Component { id: colC
        ColumnLayout { spacing: 10; Repeater { model: nd.node.kids || []; delegate: Child {} } } }
    Component { id: gridC
        GridLayout { columnSpacing: 12; rowSpacing: 8; Repeater { model: nd.node.cells || []; delegate: Child {} } } }
    Component { id: flowC
        Flow { spacing: 8; Repeater { model: nd.node.kids || []
               delegate: Loader {
                   required property var modelData
                   visible: status === Loader.Ready && item.shown
                   Component.onCompleted: setSource(Qt.resolvedUrl("ZmNode.qml"), { node: modelData })
               } } } }
    Component { id: stretchC; Item { implicitWidth: 0; implicitHeight: 0 } }
    Component { id: spaceC; Item { implicitWidth: nd.node.size || 8; implicitHeight: nd.node.size || 8 } }
    Component { id: boxC
        Loader {
            Component.onCompleted: setSource(Qt.resolvedUrl("ZmNode.qml"), { node: nd.node.child })
        } }
    Component { id: cardC
        Rectangle {
            implicitWidth: inner.implicitWidth + 36
            implicitHeight: inner.implicitHeight + 32
            radius: 16
            color: Qt.rgba(1, 1, 1, 0.035)
            border.color: Qt.rgba(1, 1, 1, 0.08)
            Rectangle {   // top light, like glass
                anchors { left: parent.left; right: parent.right; top: parent.top; margins: 1 }
                height: 40; radius: parent.radius
                gradient: Gradient {
                    GradientStop { position: 0.0; color: Qt.rgba(1, 1, 1, 0.04) }
                    GradientStop { position: 1.0; color: Qt.rgba(1, 1, 1, 0.0) }
                }
            }
            Loader {
                id: inner
                anchors.fill: parent
                anchors.margins: 16
                anchors.leftMargin: 18; anchors.rightMargin: 18
                Component.onCompleted: setSource(Qt.resolvedUrl("ZmNode.qml"), { node: nd.node.child })
            }
        } }

    Component { id: labelC
        Item {
            implicitWidth: nd.node.wrap ? Math.min(txt.implicitWidth, 900) : (pix.visible ? pix.width : txt.implicitWidth)
            implicitHeight: pix.visible ? pix.height : txt.implicitHeight
            Image { id: pix; visible: (nd.s.pixmap || "") !== ""; source: nd.s.pixmap || ""
                    width: Math.min(sourceSize.width, 240); height: width * sourceSize.height / Math.max(1, sourceSize.width) }
            Text {
                id: txt
                visible: !pix.visible
                width: parent.width
                text: nd.s.text || ""
                textFormat: Text.AutoText
                wrapMode: nd.node.wrap ? Text.WordWrap : Text.NoWrap
                elide: nd.node.wrap ? Text.ElideNone : Text.ElideRight
                color: nd.roleColor(nd.node.role)
                linkColor: "#D4AF37"
                font.pixelSize: nd.node.role === "headline" ? 24 : (nd.node.role === "sectionhdr" ? 10 : (nd.node.role === "sub" ? 12 : 13))
                font.weight: nd.node.role === "headline" ? Font.Black : (nd.node.role === "sectionhdr" ? Font.Bold : Font.Normal)
                font.letterSpacing: nd.node.role === "sectionhdr" ? 1.4 : 0
                onLinkActivated: function (l) { Qt.openUrlExternally(l) }
            }
            MouseArea { id: lma; anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.NoButton }
            ZmTip { text: nd.s.tip || ""; shown: lma.containsMouse; below: true }
        } }
    Component { id: buttonC
        ZmButton {
            text: nd.s.text || ""
            primary: nd.node.role === "primary"
            checked: !!nd.s.checkable && !!nd.s.checked
            enabled: nd.s.enabled !== false
            tip: nd.s.tip || ""
            tipBelow: true
            onClicked: page.click(nd.node.id)
        } }
    Component { id: checkC
        ZmCheck {
            text: nd.s.text || ""
            checked: !!nd.s.checked
            enabled: nd.s.enabled !== false
            tip: nd.s.tip || ""
            onToggled: page.click(nd.node.id)
        } }
    Component { id: comboC
        ZmCombo {
            ZmModel { id: comboItems; bridge: page; key: nd.node.id; field: "items" }
            items: comboItems.value
            currentIndex: nd.s.index !== undefined ? nd.s.index : -1
            enabled: nd.s.enabled !== false
            tip: nd.s.tip || ""
            onActivated: function (i) { page.selectIndex(nd.node.id, i) }
        } }
    Component { id: lineC
        ZmField {
            text: nd.s.text !== undefined ? String(nd.s.text) : ""
            placeholder: nd.s.placeholder || ""
            password: !!nd.node.password
            enabled: nd.s.enabled !== false
            implicitWidth: 240
            onEdited: function (t) { if (nd.t === "spin") page.setValue(nd.node.id, parseInt(t) || 0); else page.setText(nd.node.id, t) }
            onSubmitted: page.submit(nd.node.id)
        } }
    Component { id: textC
        Item {
            implicitHeight: nd.node.readOnly ? 180 : 110
            implicitWidth: 300
            ZmField {   // editable (e.g. the links box)
                visible: !nd.node.readOnly
                anchors.fill: parent
                multiline: true
                text: nd.s.text || ""
                placeholder: nd.s.placeholder || ""
                onEdited: function (t) { page.setText(nd.node.id, t) }
            }
            Rectangle {   // read-only log: follows the end unless the user scrolled up
                visible: !!nd.node.readOnly
                anchors.fill: parent
                radius: 12
                color: Qt.rgba(0, 0, 0, 0.35)
                border.color: Qt.rgba(1, 1, 1, 0.08)
                Flickable {
                    id: logF
                    anchors.fill: parent
                    anchors.margins: 10
                    contentHeight: logT.implicitHeight
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    property bool follow: true
                    onMovementEnded: follow = contentY >= contentHeight - height - 4
                    onContentHeightChanged: if (follow) contentY = Math.max(0, contentHeight - height)
                    TextEdit {
                        id: logT
                        width: logF.width
                        readOnly: true
                        selectByMouse: true
                        text: nd.s.text || ""
                        color: "#B8B5AC"
                        font.family: "monospace"
                        font.pixelSize: 11
                        wrapMode: TextEdit.Wrap
                        selectionColor: Qt.rgba(0.83, 0.69, 0.22, 0.45)
                    }
                }
            }
        } }
    Component { id: tableC
        Item {
            implicitHeight: 260
            implicitWidth: 400
            readonly property var empty: page.state["empty." + nd.node.id] || ({})
            ZmModel { id: rowsModel; bridge: page; key: nd.node.id; field: "rows"; onAboutToChange: table.hold() }
            ZmTable {
                id: table
                anchors.fill: parent
                rows: rowsModel.value
                headers: nd.s.headers || []
                current: nd.s.current !== undefined ? nd.s.current : -1
                showIcon: rowsModel.value.length > 0 && rowsModel.value.some(function (r) { return r.icon !== "" })
                onRowClicked: function (r) { page.selectRow(nd.node.id, r) }
                onRowActivated: function (r) { page.activateRow(nd.node.id, r) }
                onRowChecked: function (r) { page.toggleCheck(nd.node.id, r) }
            }
            Column {   // the classic screen's empty state, same text and action
                visible: !!parent.empty.shown
                anchors.centerIn: parent
                width: Math.min(parent.width - 40, 460)
                spacing: 8
                Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                       text: parent.parent.empty.title || ""; color: "#F2F0E8"; font.pixelSize: 16; font.weight: Font.DemiBold }
                Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
                       text: parent.parent.empty.hint || ""; color: "#A9A69D"; font.pixelSize: 12 }
                ZmButton {
                    anchors.horizontalCenter: parent.horizontalCenter
                    visible: !!parent.parent.empty.hasAction
                    primary: true
                    text: parent.parent.empty.action || ""
                    onClicked: page.runWith("emptyAction", nd.node.id)
                }
            }
        } }
    Component { id: listC
        Rectangle {
            implicitHeight: 200
            implicitWidth: 300
            radius: 12
            color: Qt.rgba(1, 1, 1, 0.03)
            ZmModel { id: lvItems; bridge: page; key: nd.node.id; field: "items" }
            ListView {
                id: lv
                anchors.fill: parent
                anchors.margins: 6
                clip: true
                model: lvItems.value
                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    width: lv.width; height: 36; radius: 8
                    color: index === nd.s.current ? Qt.rgba(0.83, 0.69, 0.22, 0.13) : (ima.containsMouse ? Qt.rgba(1, 1, 1, 0.05) : "transparent")
                    Row {
                        anchors.verticalCenter: parent.verticalCenter; x: 8; spacing: 8
                        Image { width: 24; height: 24; visible: (parent.parent.modelData.icon || "") !== ""
                                source: parent.parent.modelData.icon || ""; sourceSize: Qt.size(48, 48) }
                        Text { text: parent.parent.modelData.text; color: "#E6E3DA"; font.pixelSize: 12 }
                    }
                    MouseArea { id: ima; anchors.fill: parent; hoverEnabled: true
                                onClicked: page.activateItem(nd.node.id, parent.index) }
                }
            }
        } }
    Component { id: progressC
        Item {
            implicitHeight: 14
            implicitWidth: 160
            Rectangle {
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width; height: 6; radius: 3
                color: Qt.rgba(1, 1, 1, 0.10)
                Rectangle {
                    height: parent.height; radius: 3; color: "#D4AF37"
                    width: parent.width * Math.max(0, Math.min(1, ((nd.s.value || 0) - (nd.s.min || 0)) / Math.max(1, (nd.s.max || 100) - (nd.s.min || 0))))
                    Behavior on width { NumberAnimation { duration: 250 } }
                }
            }
        } }
    Component { id: sliderC
        ZmSlider {
            implicitWidth: 160
            value: (nd.s.value || 0) - (nd.s.min || 0)
            maximum: Math.max(1, (nd.s.max || 100) - (nd.s.min || 0))
            live: true
            fill: "#D4AF37"
            onMoved: function (v) { page.setValue(nd.node.id, Math.round(v) + (nd.s.min || 0)) }
        } }
}
