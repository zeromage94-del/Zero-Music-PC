// Zero Music: left sidebar (Qt Quick). Mirrors the classic navigation buttons; clicking an
// item clicks the same button, so tabs, library views and history work exactly as before.
import QtQuick
import QtQuick.Layouts

Item {
    id: root
    readonly property color gold: "#D4AF37"
    readonly property color ink: "#F2F0E8"
    readonly property color inkSoft: "#929292"
    readonly property bool reducedMotion: typeof zmReducedMotion !== "undefined" && zmReducedMotion
    readonly property var st: shell.state
    readonly property bool compact: !!st.compact
    function w(name) { return st[name] || ({}) }
    ZmModel { id: navModel; bridge: shell; key: "nav" }
    ZmModel { id: plModel; bridge: shell; key: "playlists"; field: "items" }
    function hex(c) { return c.toString().replace("#", "").slice(-6) }

    ColumnLayout {
        anchors.fill: parent
        anchors.topMargin: 12
        anchors.bottomMargin: 12
        anchors.leftMargin: root.compact ? 6 : 10
        anchors.rightMargin: root.compact ? 6 : 10
        spacing: 4

        // ---- brand + collapse ------------------------------------------------------------------
        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: root.compact ? 0 : 4
            Layout.bottomMargin: 8
            spacing: 8
            Image {
                visible: !root.compact
                Layout.preferredWidth: 30; Layout.preferredHeight: 30
                sourceSize: Qt.size(60, 60)
                source: "image://zm/brand/1"
            }
            Text {
                visible: !root.compact
                text: "ZERO MUSIC"
                color: root.ink
                font.pixelSize: 14
                font.weight: Font.Black
                font.letterSpacing: 1.6
                Layout.fillWidth: true
            }
            ZmIconButton {
                Layout.alignment: root.compact ? Qt.AlignHCenter : Qt.AlignRight
                Layout.fillWidth: root.compact
                family: "line"
                kind: root.compact ? "expand" : "collapse"
                tint: root.inkSoft
                iconSize: 18
                tip: "Recolher / expandir a barra lateral"
                tipBelow: true
                onClicked: shell.click("collapse")
            }
        }

        // ---- navigation ------------------------------------------------------------------------
        Repeater {
            model: navModel.value
            delegate: ColumnLayout {
                id: navEntry
                required property var modelData
                required property int index
                Layout.fillWidth: true
                spacing: 0
                Text {   // section header (first item of a titled section)
                    visible: !root.compact && navEntry.modelData.header !== ""
                    text: navEntry.modelData.header
                    color: Qt.rgba(1, 1, 1, 0.42)
                    font.pixelSize: 10
                    font.weight: Font.Bold
                    font.letterSpacing: 1.4
                    Layout.topMargin: 12
                    Layout.bottomMargin: 4
                    Layout.leftMargin: 10
                }
                Rectangle {
                    id: navItem
                    readonly property bool checked: !!navEntry.modelData.checked
                    Layout.fillWidth: true
                    Layout.preferredHeight: 38
                    radius: 10
                    color: checked ? Qt.rgba(0.83, 0.69, 0.22, 0.13)
                                   : (navMa.containsMouse ? Qt.rgba(1, 1, 1, 0.06) : "transparent")
                    Behavior on color { ColorAnimation { duration: 140 } }
                    Rectangle {   // gold indicator
                        width: 3
                        radius: 1.5
                        height: navItem.checked ? 18 : 0
                        anchors.left: parent.left
                        anchors.verticalCenter: parent.verticalCenter
                        color: root.gold
                        Behavior on height { NumberAnimation { duration: root.reducedMotion ? 0 : 180; easing.type: Easing.OutCubic } }
                    }
                    Row {
                        anchors.verticalCenter: parent.verticalCenter
                        x: root.compact ? (parent.width - 20) / 2 : 12
                        spacing: 12
                        Image {
                            width: 20; height: 20
                            sourceSize: Qt.size(40, 40)
                            anchors.verticalCenter: parent.verticalCenter
                            source: "image://zm/line/" + navEntry.modelData.icon + "/"
                                    + root.hex(navItem.checked ? root.gold : (navMa.containsMouse ? "#d8d8d8" : root.inkSoft))
                        }
                        Text {
                            visible: !root.compact
                            anchors.verticalCenter: parent.verticalCenter
                            text: navEntry.modelData.text
                            color: navItem.checked ? root.ink : "#c9c6bd"
                            font.pixelSize: 13
                            font.weight: navItem.checked ? Font.DemiBold : Font.Normal
                        }
                    }
                    scale: navMa.pressed ? 0.97 : 1
                    Behavior on scale { NumberAnimation { duration: 90 } }
                    MouseArea {
                        id: navMa
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: shell.runWith("nav", navEntry.index)
                    }
                    ZmTip { text: root.compact ? navEntry.modelData.text : ""; shown: navMa.containsMouse; below: true }
                }
            }
        }

        // ---- TIDAL playlists -----------------------------------------------------------------
        RowLayout {
            visible: !root.compact
            Layout.fillWidth: true
            Layout.topMargin: 12
            Layout.leftMargin: 10
            Text {
                text: "PLAYLISTS TIDAL"
                color: Qt.rgba(1, 1, 1, 0.42)
                font.pixelSize: 10
                font.weight: Font.Bold
                font.letterSpacing: 1.4
                Layout.fillWidth: true
            }
            ZmIconButton {
                kind: "refresh"; iconSize: 14; tint: root.inkSoft
                tip: "Atualizar playlists do TIDAL"
                onClicked: shell.run("refreshPlaylists")
            }
        }
        ListView {
            id: plList
            visible: !root.compact
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 2
            boundsBehavior: Flickable.StopAtBounds
            model: plModel.value
            delegate: Rectangle {
                id: plItem
                required property var modelData
                required property int index
                width: plList.width
                height: 44
                radius: 8
                color: plMa.containsMouse ? Qt.rgba(1, 1, 1, 0.06)
                       : (w("playlists").current === index ? Qt.rgba(1, 1, 1, 0.04) : "transparent")
                Row {
                    anchors.verticalCenter: parent.verticalCenter
                    x: 6
                    spacing: 10
                    Rectangle {
                        width: 34; height: 34; radius: 6
                        color: "#1a1a1e"
                        clip: true
                        Image {
                            anchors.fill: parent
                            source: plItem.modelData.icon || ""
                            fillMode: Image.PreserveAspectCrop
                            sourceSize: Qt.size(68, 68)
                        }
                    }
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        width: plItem.width - 56
                        text: plItem.modelData.text
                        color: "#d6d3ca"
                        font.pixelSize: 12
                        elide: Text.ElideRight
                    }
                }
                MouseArea {
                    id: plMa
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: shell.activateItem("playlists", plItem.index)
                }
                ZmTip { text: plItem.modelData.tip || ""; shown: plMa.containsMouse && text !== ""; below: true }
            }
        }
        Item { visible: root.compact; Layout.fillHeight: true }

        // ---- queue summary card ---------------------------------------------------------------
        Rectangle {
            visible: !root.compact
            Layout.fillWidth: true
            Layout.preferredHeight: cardCol.implicitHeight + 18
            radius: 12
            color: Qt.rgba(1, 1, 1, 0.045)
            border.color: Qt.rgba(1, 1, 1, 0.08)
            ColumnLayout {
                id: cardCol
                anchors.fill: parent
                anchors.margins: 9
                spacing: 6
                Text {
                    Layout.fillWidth: true
                    text: w("queueLbl").text || ""
                    color: "#a9a69d"
                    font.pixelSize: 11
                    wrapMode: Text.WordWrap
                }
                ZmButton {
                    Layout.fillWidth: true
                    implicitHeight: 28
                    kind: "folder"
                    text: w("openLast").text || "Abrir último download"
                    fontSize: 11
                    onClicked: shell.click("openLast")
                }
            }
        }
    }
}
