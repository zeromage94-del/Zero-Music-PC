// Zero Music: card-shelf pages (Início and Rádio) in Qt Quick.
// Each shelf mirrors one classic card row; clicking a card clicks the same row item, so the
// existing handlers (play history, open album, start a station, connect Spotify...) do the work.
import QtQuick
import QtQuick.Layouts

Item {
    id: root
    readonly property color gold: "#D4AF37"
    readonly property color ink: "#F2F0E8"
    readonly property color inkSoft: "#A9A69D"
    readonly property bool reducedMotion: typeof zmReducedMotion !== "undefined" && zmReducedMotion
    readonly property var st: page.state
    function w(name) { return st[name] || ({}) }
    ZmModel { id: sectionsModel; bridge: page; key: "sections" }
    readonly property int cardSize: st.cardSize || 168
    readonly property bool roundArtists: !!st.roundArtists

    Flickable {
        id: flick
        anchors.fill: parent
        contentWidth: width
        contentHeight: col.implicitHeight + 40
        boundsBehavior: Flickable.StopAtBounds
        clip: true
        flickDeceleration: 4000
        maximumFlickVelocity: 3500

        ColumnLayout {
            id: col
            x: 6
            width: flick.width - 22
            spacing: 6

            // ---- header -----------------------------------------------------------------------
            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: 4
                spacing: 10
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 4
                    Text {
                        text: root.st.headline || root.w("greeting").text || ""
                        color: "#ffffff"
                        font.pixelSize: 30
                        font.weight: Font.Black
                        font.letterSpacing: -0.4
                        Layout.fillWidth: true
                        elide: Text.ElideRight
                    }
                    Text {
                        text: root.w("sub").text || ""
                        color: root.inkSoft
                        font.pixelSize: 13
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                    }
                }
                ZmButton {
                    visible: root.w("spotify").visible === true
                    text: root.w("spotify").text || ""
                    primary: (root.w("spotify").text || "").indexOf("conectado") < 0
                    tip: root.w("spotify").tip || ""
                    tipBelow: true
                    onClicked: page.click("spotify")
                }
                ZmIconButton {
                    visible: root.w("refresh").visible === true
                    kind: "refresh"; iconSize: 17
                    enabledLook: root.w("refresh").enabled !== false
                    tip: root.w("refresh").tip || "Atualizar"
                    tipBelow: true
                    hoverFill: Qt.rgba(1, 1, 1, 0.14)
                    onClicked: page.click("refresh")
                    RotationAnimator on rotation {
                        running: root.w("refresh").enabled === false && !root.reducedMotion
                        from: 0; to: 360; duration: 900; loops: Animation.Infinite
                    }
                }
            }

            // ---- shelves ------------------------------------------------------------------------
            Repeater {
                model: sectionsModel.value
                delegate: ColumnLayout {
                    id: shelf
                    required property var modelData
                    readonly property var lst: root.st["sec." + modelData.key] || ({})
                    ZmModel { id: itemsModel; bridge: page; key: "sec." + shelf.modelData.key; field: "items" }
                    readonly property var items: itemsModel.value
                    visible: lst.visible !== false && items.length > 0
                    Layout.fillWidth: true
                    Layout.topMargin: 18
                    spacing: 10

                    RowLayout {
                        Layout.fillWidth: true
                        Text {
                            text: shelf.modelData.title
                            color: "#ffffff"
                            font.pixelSize: 19
                            font.weight: Font.Bold
                            Layout.fillWidth: true
                        }
                        ZmIconButton {
                            kind: "chevron_left"; iconSize: 16
                            enabledLook: !row.atXBeginning
                            onClicked: row.page(-1)
                        }
                        ZmIconButton {
                            kind: "chevron_right"; iconSize: 16
                            enabledLook: !row.atXEnd
                            onClicked: row.page(1)
                        }
                    }
                    ListView {
                        id: row
                        Layout.fillWidth: true
                        Layout.preferredHeight: root.cardSize + 64
                        orientation: ListView.Horizontal
                        spacing: 18
                        clip: true
                        boundsBehavior: Flickable.StopAtBounds
                        topMargin: 8
                        model: shelf.items
                        function page(dir) {
                            var target = Math.max(0, Math.min(contentWidth - width, contentX + dir * width * 0.85))
                            scrollAnim.to = target
                            scrollAnim.restart()
                        }
                        NumberAnimation { id: scrollAnim; target: row; property: "contentX"
                                          duration: root.reducedMotion ? 0 : 420; easing.type: Easing.OutCubic }
                        delegate: ZmCard {
                            required property var modelData
                            required property int index
                            readonly property var parts: (modelData.text || "").split("\n")
                            size: root.cardSize
                            source: modelData.icon || ""
                            title: parts[0] || ""
                            subtitle: parts.length > 1 ? parts.slice(1).join(" ") : ""
                            tip: modelData.tip || ""
                            round: root.roundArtists && shelf.modelData.key === "artists"
                            onClicked: page.activateItem("sec." + shelf.modelData.key, index)
                            onPlayClicked: page.activateItem("sec." + shelf.modelData.key, index)
                        }
                    }
                }
            }

            Text {
                visible: root.w("empty").visible === true
                Layout.fillWidth: true
                Layout.topMargin: 40
                horizontalAlignment: Text.AlignHCenter
                text: root.w("empty").text || ""
                color: root.inkSoft
                font.pixelSize: 14
                wrapMode: Text.WordWrap
            }
        }
    }
    ZmScrollBar { flick: flick; anchors.right: parent.right; anchors.top: parent.top }
}
