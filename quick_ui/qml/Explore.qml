// Zero Music: "Explorar TIDAL" in Qt Quick.
// Search, curated chips, TIDAL mixes and the track list all act through the classic widgets
// (same search, same playlist loading, same play / download / similar code).
import QtQuick
import QtQuick.Effects
import QtQuick.Layouts

Item {
    id: root
    readonly property color gold: "#D4AF37"
    readonly property color ink: "#F2F0E8"
    readonly property color inkSoft: "#A9A69D"
    readonly property bool reducedMotion: typeof zmReducedMotion !== "undefined" && zmReducedMotion
    readonly property var st: page.state
    function w(name) { return st[name] || ({}) }
    ZmModel { id: tracksModel; bridge: page; key: "tracks"; field: "rows"
              onAboutToChange: { root.keepY = list.contentY; root.keepActive = true } }
    ZmModel { id: mixesModel; bridge: page; key: "mixes" }
    ZmModel { id: chipsModel; bridge: page; key: "chips" }
    ZmModel { id: heroBtnsModel; bridge: page; key: "heroBtns" }
    readonly property var tracks: tracksModel.value
    property real keepY: 0
    property bool keepActive: false
    onTracksChanged: {   // a thumbnail arriving must not send the list back to the top
        if (keepActive) {
            keepActive = false
            var y = keepY
            Qt.callLater(function () { list.contentY = Math.min(y, Math.max(list.originY, list.contentHeight + list.originY - list.height)) })
        }
    }
    readonly property int current: w("tracks").current !== undefined ? w("tracks").current : -1
    readonly property var heroIcons: ["play", "shuffle", "sparkle", "check", "download"]

    Connections {
        target: page
        function onStateChanged() {
            var t = root.w("exSearch").text
            if (t !== undefined && list.headerItem && t !== list.headerItem.searchText)
                list.headerItem.setSearch(t)
        }
    }

    ListView {
        id: list
        anchors.fill: parent
        anchors.rightMargin: 12
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        flickDeceleration: 4000
        maximumFlickVelocity: 3500
        model: root.tracks
        cacheBuffer: 600

        header: Item {
            id: hdr
            width: list.width
            height: hdrCol.implicitHeight + 14
            property alias searchText: search.text
            function setSearch(t) { search.text = t }
            // ListView keeps its old offset when the header grows (covers, mixes): stay at the top
            property real lastH: 0
            onHeightChanged: {
                if (!list.moving && list.contentY <= -lastH + 2) list.contentY = -height
                lastH = height
            }

            ColumnLayout {
                id: hdrCol
                width: parent.width
                spacing: 12

                // title + search
                RowLayout {
                    Layout.fillWidth: true
                    Layout.topMargin: 4
                    spacing: 12
                    Text { text: "Explorar TIDAL"; color: "#ffffff"; font.pixelSize: 30; font.weight: Font.Black }
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 38
                        radius: 19
                        color: search.activeFocus ? Qt.rgba(1, 1, 1, 0.10) : Qt.rgba(1, 1, 1, 0.06)
                        border.color: search.activeFocus ? Qt.rgba(0.83, 0.69, 0.22, 0.65) : Qt.rgba(1, 1, 1, 0.10)
                        Image {
                            id: sIcon
                            anchors.left: parent.left; anchors.leftMargin: 14
                            anchors.verticalCenter: parent.verticalCenter
                            width: 16; height: 16; sourceSize: Qt.size(32, 32)
                            source: "image://zm/icon/search/" + (search.activeFocus ? "D4AF37" : "8a877f")
                        }
                        TextInput {
                            id: search
                            anchors.left: sIcon.right; anchors.leftMargin: 10
                            anchors.right: parent.right; anchors.rightMargin: 14
                            anchors.verticalCenter: parent.verticalCenter
                            color: root.ink; font.pixelSize: 13; clip: true; selectByMouse: true
                            selectionColor: Qt.rgba(0.83, 0.69, 0.22, 0.45)
                            onTextEdited: page.setText("exSearch", text)
                            Keys.onReturnPressed: page.submit("exSearch")
                            Keys.onEnterPressed: page.submit("exSearch")
                            Text {
                                anchors.fill: parent; verticalAlignment: Text.AlignVCenter
                                visible: search.text === ""
                                text: root.w("exSearch").placeholder || "Buscar no TIDAL"
                                color: "#77746c"; font.pixelSize: 13; elide: Text.ElideRight
                            }
                        }
                    }
                    ZmButton { primary: true; kind: "search"; text: "Buscar"; onClicked: page.submit("exSearch") }
                }

                // curated chips
                Flow {
                    Layout.fillWidth: true
                    spacing: 8
                    Repeater {
                        model: chipsModel.value
                        delegate: ZmButton {
                            required property var modelData
                            required property int index
                            text: modelData.text
                            implicitHeight: 30
                            onClicked: page.runWith("chip", index)
                        }
                    }
                }

                // TIDAL mixes / playlists shelf
                ListView {
                    id: mixes
                    visible: root.st.mixesVisible === true && mixesModel.value.length > 0
                    Layout.fillWidth: true
                    Layout.preferredHeight: visible ? 214 : 0
                    orientation: ListView.Horizontal
                    spacing: 16
                    clip: true
                    topMargin: 8
                    boundsBehavior: Flickable.StopAtBounds
                    model: mixesModel.value
                    delegate: Item {
                        id: mix
                        required property var modelData
                        required property int index
                        width: 150; height: 200
                        ZmCard {
                            size: 150
                            source: mix.modelData.cover || ""
                            title: mix.modelData.title || ""
                            subtitle: mix.modelData.sub || ""
                            onClicked: page.runWith("mixOpen", mix.index)
                            onPlayClicked: page.runWith("mixPlay", mix.index)
                        }
                        ZmIconButton {   // queue the whole playlist for download
                            x: 6; y: 6
                            kind: "download"; iconSize: 14; tint: "#ffffff"
                            hoverFill: Qt.rgba(0, 0, 0, 0.55)
                            tip: "Baixar a playlist (FLAC)"
                            onClicked: page.runWith("mixDownload", mix.index)
                        }
                    }
                }

                // hero
                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 168
                    radius: 18
                    color: "#121110"
                    clip: true
                    border.color: Qt.rgba(1, 1, 1, 0.08)
                    Image {
                        id: heroBg
                        anchors.fill: parent
                        source: root.w("heroCover").pixmap || ""
                        sourceSize: Qt.size(24, 24)
                        fillMode: Image.PreserveAspectCrop
                        visible: false
                        layer.enabled: true
                    }
                    MultiEffect {
                        anchors.fill: parent
                        source: heroBg
                        blurEnabled: true; blur: 1.0; blurMax: 48
                        opacity: heroBg.status === Image.Ready ? 0.5 : 0
                        Behavior on opacity { NumberAnimation { duration: 400 } }
                    }
                    Rectangle {
                        anchors.fill: parent
                        gradient: Gradient {
                            orientation: Gradient.Horizontal
                            GradientStop { position: 0.0; color: Qt.rgba(0.05, 0.05, 0.05, 0.35) }
                            GradientStop { position: 1.0; color: Qt.rgba(0.04, 0.04, 0.04, 0.85) }
                        }
                    }
                    RowLayout {
                        anchors.fill: parent
                        anchors.margins: 18
                        spacing: 20
                        Item {
                            Layout.preferredWidth: 132; Layout.preferredHeight: 132
                            Rectangle { id: hcBg; anchors.fill: parent; radius: 12; color: "#1b1a1e"
                                        border.color: Qt.rgba(1, 1, 1, 0.08) }
                            Image {
                                id: hc
                                anchors.fill: parent
                                source: root.w("heroCover").pixmap || ""
                                sourceSize: Qt.size(264, 264)
                                fillMode: Image.PreserveAspectCrop
                                visible: false
                                layer.enabled: true
                            }
                            Rectangle { id: hcMask; anchors.fill: parent; radius: 12; visible: false; layer.enabled: true }
                            MultiEffect { anchors.fill: parent; source: hc; maskEnabled: true; maskSource: hcMask
                                          visible: hc.status === Image.Ready }
                            Image {
                                anchors.centerIn: parent; width: 36; height: 36; sourceSize: Qt.size(72, 72)
                                visible: hc.status !== Image.Ready
                                source: "image://zm/icon/list/D4AF37"
                            }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 6
                            Text { text: root.w("heroBadge").text || ""; color: root.gold; font.pixelSize: 11
                                   font.weight: Font.Black; font.letterSpacing: 1.2 }
                            Text { text: root.w("heroTitle").text || ""; color: "#ffffff"; font.pixelSize: 24
                                   font.weight: Font.Black; Layout.fillWidth: true; elide: Text.ElideRight }
                            Text { text: root.w("status").text || ""; color: root.inkSoft; font.pixelSize: 12
                                   Layout.fillWidth: true; elide: Text.ElideRight }
                            Flow {
                                Layout.fillWidth: true
                                Layout.topMargin: 6
                                spacing: 8
                                Repeater {
                                    model: heroBtnsModel.value
                                    delegate: ZmButton {
                                        required property var modelData
                                        required property int index
                                        primary: index === 0
                                        kind: root.heroIcons[index] || ""
                                        text: modelData.text
                                        tip: modelData.tip || ""
                                        onClicked: page.runWith("heroBtn", index)
                                    }
                                }
                            }
                        }
                    }
                }

                // column headers
                RowLayout {
                    visible: root.tracks.length > 0
                    Layout.fillWidth: true
                    Layout.leftMargin: 10
                    Layout.rightMargin: 10
                    spacing: 12
                    Text { Layout.preferredWidth: 28; text: "#"; color: "#77746c"; font.pixelSize: 11; horizontalAlignment: Text.AlignHCenter }
                    Text { Layout.preferredWidth: 40; text: "" }
                    Text { Layout.fillWidth: true; Layout.preferredWidth: 3; text: "TÍTULO"; color: "#77746c"; font.pixelSize: 11; font.letterSpacing: 1 }
                    Text { Layout.fillWidth: true; Layout.preferredWidth: 2; text: "ÁLBUM"; color: "#77746c"; font.pixelSize: 11; font.letterSpacing: 1 }
                    Text { Layout.preferredWidth: 110; text: "QUALIDADE"; color: "#77746c"; font.pixelSize: 11; font.letterSpacing: 1 }
                }
                Rectangle { visible: root.tracks.length > 0; Layout.fillWidth: true; height: 1; color: Qt.rgba(1, 1, 1, 0.07) }
            }
        }

        delegate: Rectangle {
            id: rowItem
            required property var modelData
            required property int index
            readonly property var c: modelData.cells || []
            readonly property bool isCurrent: modelData.row === root.current
            width: list.width
            height: 56
            radius: 8
            color: isCurrent ? Qt.rgba(0.83, 0.69, 0.22, 0.12)
                             : (rowMa.containsMouse ? Qt.rgba(1, 1, 1, 0.05) : "transparent")
            MouseArea {
                id: rowMa
                anchors.fill: parent
                hoverEnabled: true
                onClicked: page.selectRow("tracks", rowItem.modelData.row)
                onDoubleClicked: page.activateRow("tracks", rowItem.modelData.row)
            }
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 10
                anchors.rightMargin: 10
                spacing: 12
                Item {   // number / checkbox (checked rows are the ones "Baixar selecionadas" downloads)
                    Layout.preferredWidth: 28; Layout.fillHeight: true
                    Rectangle {
                        anchors.centerIn: parent
                        width: 18; height: 18; radius: 5
                        visible: rowItem.modelData.checkable
                        color: rowItem.modelData.checked ? root.gold : "transparent"
                        border.color: rowItem.modelData.checked ? root.gold : Qt.rgba(1, 1, 1, 0.3)
                        opacity: (rowMa.containsMouse || chkMa.containsMouse || !rowItem.modelData.checked) ? 1 : 0
                        Image { anchors.centerIn: parent; width: 12; height: 12; sourceSize: Qt.size(24, 24)
                                visible: rowItem.modelData.checked; source: "image://zm/icon/check/141414" }
                        MouseArea { id: chkMa; anchors.fill: parent; anchors.margins: -6; hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: page.toggleCheck("tracks", rowItem.modelData.row) }
                    }
                    Text {
                        anchors.centerIn: parent
                        visible: !(rowMa.containsMouse || chkMa.containsMouse) && (rowItem.modelData.checked || !rowItem.modelData.checkable)
                        text: rowItem.c[0] || ""
                        color: rowItem.isCurrent ? root.gold : "#8a877f"
                        font.pixelSize: 12
                        font.family: "monospace"
                    }
                }
                Item {
                    Layout.preferredWidth: 40; Layout.preferredHeight: 40
                    Rectangle { anchors.fill: parent; radius: 6; color: "#1b1a1e" }
                    Image {
                        id: thumb
                        anchors.fill: parent
                        source: rowItem.modelData.icon || ""
                        sourceSize: Qt.size(80, 80)
                        fillMode: Image.PreserveAspectCrop
                    }
                    Rectangle {   // play on hover
                        anchors.fill: parent; radius: 6
                        color: Qt.rgba(0, 0, 0, 0.55)
                        opacity: rowMa.containsMouse || playMa.containsMouse ? 1 : 0
                        Behavior on opacity { NumberAnimation { duration: 120 } }
                        Image { anchors.centerIn: parent; width: 16; height: 16; sourceSize: Qt.size(32, 32)
                                source: "image://zm/icon/play/ffffff" }
                        MouseArea { id: playMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    onClicked: page.activateRow("tracks", rowItem.modelData.row) }
                    }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 3
                    spacing: 2
                    Text { Layout.fillWidth: true; text: rowItem.c[1] || ""; elide: Text.ElideRight
                           color: rowItem.isCurrent ? root.gold : root.ink; font.pixelSize: 13; font.weight: Font.Medium }
                    Text { Layout.fillWidth: true; text: rowItem.c[2] || ""; elide: Text.ElideRight
                           color: root.inkSoft; font.pixelSize: 12 }
                }
                Text { Layout.fillWidth: true; Layout.preferredWidth: 2; text: rowItem.c[3] || ""; elide: Text.ElideRight
                       color: root.inkSoft; font.pixelSize: 12 }
                Item {
                    Layout.preferredWidth: 110; Layout.preferredHeight: 22
                    Rectangle {
                        visible: (rowItem.c[4] || "") !== ""
                        anchors.verticalCenter: parent.verticalCenter
                        width: Math.min(parent.width, qt.implicitWidth + 14); height: 20; radius: 10
                        color: "transparent"
                        border.color: (rowItem.c[4] || "").indexOf("24") >= 0 ? Qt.rgba(0.83, 0.69, 0.22, 0.6) : Qt.rgba(1, 1, 1, 0.18)
                        Text { id: qt; anchors.centerIn: parent; text: rowItem.c[4] || ""; font.pixelSize: 10
                               font.weight: Font.DemiBold
                               color: (rowItem.c[4] || "").indexOf("24") >= 0 ? root.gold : root.inkSoft }
                    }
                }
            }
        }
    }
    ZmScrollBar { flick: list; anchors.right: parent.right; anchors.top: parent.top }
}
