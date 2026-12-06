// Zero Music: bottom player bar (Qt Quick).
// Glass bar tinted by the current cover. Track info comes from `shell` (mirror of the classic
// bar's widgets) and playback from `np`; every button calls the same Python method as before.
import QtQuick
import QtQuick.Effects
import QtQuick.Layouts

Item {
    id: root
    readonly property color gold: "#D4AF37"
    readonly property color ink: "#F2F0E8"
    readonly property color inkSoft: "#A9A69D"
    readonly property bool reducedMotion: typeof zmReducedMotion !== "undefined" && zmReducedMotion

    readonly property var st: shell.state
    readonly property var ns: np.state
    function w(name) { return st[name] || ({}) }

    // position: player hooks push it; between pushes we extrapolate (4 Hz is enough for a bar)
    property real pos: np.position
    Timer {
        interval: 250; repeat: true; running: np.playing && root.visible
        onTriggered: {
            var p = np.position + (Date.now() - np.positionWallMs)
            root.pos = np.duration > 0 ? Math.min(p, np.duration) : p
        }
    }
    Connections {
        target: np
        function onPositionChanged() { if (!np.playing) root.pos = np.position }
    }
    function fmt(ms) {
        ms = Math.max(0, Math.floor(ms / 1000))
        var h = Math.floor(ms / 3600), m = Math.floor((ms % 3600) / 60), s = ms % 60
        return (h > 0 ? h + ":" + (m < 10 ? "0" : "") : "") + m + ":" + (s < 10 ? "0" : "") + s
    }

    // ---- glass background tinted by the cover ------------------------------------------------
    Rectangle {
        id: bg
        anchors.fill: parent
        radius: 16
        color: "#0d0c0a"
        clip: true
        layer.enabled: true
        Image {
            id: bgCover
            anchors.centerIn: parent
            width: parent.width * 1.2; height: width
            source: ns.cover || ""
            sourceSize: Qt.size(32, 32)
            fillMode: Image.PreserveAspectCrop
            smooth: true
            visible: false
            layer.enabled: true
        }
        MultiEffect {
            anchors.fill: bgCover
            source: bgCover
            blurEnabled: true
            blur: 1.0
            blurMax: 48
            saturation: 0.15
            opacity: bgCover.status === Image.Ready ? 0.55 : 0
            Behavior on opacity { NumberAnimation { duration: root.reducedMotion ? 0 : 600 } }
        }
        Rectangle {
            anchors.fill: parent
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0.0; color: Qt.rgba(0.05, 0.05, 0.05, 0.55) }
                GradientStop { position: 0.5; color: Qt.rgba(0.03, 0.03, 0.03, 0.78) }
                GradientStop { position: 1.0; color: Qt.rgba(0.05, 0.05, 0.05, 0.62) }
            }
        }
    }
    Rectangle {   // border + gold hairline on top
        anchors.fill: parent
        radius: 16
        color: "transparent"
        border.color: Qt.rgba(1, 1, 1, 0.09)
    }
    Rectangle {
        anchors { left: parent.left; right: parent.right; top: parent.top; leftMargin: 18; rightMargin: 18 }
        height: 1
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0.0; color: "transparent" }
            GradientStop { position: 0.5; color: Qt.rgba(0.83, 0.69, 0.22, 0.45) }
            GradientStop { position: 1.0; color: "transparent" }
        }
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 12
        anchors.rightMargin: 14
        spacing: 14

        // ---- left: cover + title ------------------------------------------------------------
        Item {
            id: coverBox
            Layout.preferredWidth: 54; Layout.preferredHeight: 54
            Layout.alignment: Qt.AlignVCenter
            Rectangle {
                id: coverClip
                anchors.fill: parent
                radius: 9
                color: "#16151a"
                border.color: Qt.rgba(1, 1, 1, 0.08)
                clip: true
                Image {
                    id: coverImg
                    anchors.fill: parent
                    source: ns.cover || ""
                    sourceSize: Qt.size(108, 108)
                    fillMode: Image.PreserveAspectCrop
                    visible: false
                    layer.enabled: true
                }
                Rectangle { id: coverMask; anchors.fill: parent; radius: 9; visible: false; layer.enabled: true }
                MultiEffect {
                    anchors.fill: parent
                    source: coverImg
                    maskEnabled: true
                    maskSource: coverMask
                    visible: coverImg.status === Image.Ready
                }
                Image {
                    anchors.centerIn: parent
                    width: 22; height: 22
                    sourceSize: Qt.size(44, 44)
                    visible: coverImg.status !== Image.Ready
                    source: "image://zm/icon/list/D4AF37"
                }
            }
            scale: coverMa.pressed ? 0.94 : (coverMa.containsMouse ? 1.04 : 1)
            Behavior on scale { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
            MouseArea {
                id: coverMa
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: shell.run("fullscreen")
            }
            ZmTip { text: "Abrir / fechar o player em tela cheia"; shown: coverMa.containsMouse }
        }

        ColumnLayout {
            Layout.preferredWidth: Math.min(300, root.width * 0.22)
            Layout.maximumWidth: 300
            Layout.alignment: Qt.AlignVCenter
            spacing: 2
            RowLayout {
                spacing: 6
                Layout.fillWidth: true
                Text {
                    id: titleTxt
                    Layout.maximumWidth: Math.max(40, Math.min(300, root.width * 0.22) - 34)
                    text: w("title").text || ""
                    color: "#ffffff"
                    font.pixelSize: 13
                    font.weight: Font.Bold
                    elide: Text.ElideRight
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: shell.run("lyrics") }
                }
                ZmIconButton {
                    kind: w("fav").checked ? "heart_filled" : "heart"
                    iconSize: 16
                    active: !!w("fav").checked
                    tint: root.inkSoft
                    tip: w("fav").tip || "Favoritar"
                    visible: w("fav").visible !== false
                    onClicked: shell.click("fav")
                }
                Item { Layout.fillWidth: true }
            }
            Text {
                Layout.fillWidth: true
                text: w("sub").text || ""
                color: root.inkSoft
                font.pixelSize: 11
                elide: Text.ElideRight
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: shell.run("lyrics") }
            }
        }

        // ---- center: transport + seek -------------------------------------------------------
        ColumnLayout {
            Layout.fillWidth: true
            Layout.minimumWidth: 260
            Layout.alignment: Qt.AlignVCenter
            spacing: 0
            RowLayout {
                Layout.alignment: Qt.AlignHCenter
                spacing: 14
                ZmIconButton {
                    kind: "shuffle"; iconSize: 17; tint: root.inkSoft
                    active: !!w("shuffle").checked
                    tip: "Modo aleatório"
                    onClicked: shell.setChecked("shuffle", !w("shuffle").checked)
                }
                ZmIconButton { kind: "prev"; iconSize: 18; tip: "Faixa anterior"; onClicked: np.previous() }
                Rectangle {
                    id: playBtn
                    Layout.preferredWidth: 38; Layout.preferredHeight: 38
                    radius: 19
                    color: playMa.pressed ? "#cfcfcf" : (playMa.containsMouse ? "#ffffff" : "#F2F0E8")
                    scale: playMa.pressed ? 0.92 : (playMa.containsMouse ? 1.06 : 1)
                    Behavior on scale { NumberAnimation { duration: 120; easing.type: Easing.OutBack } }
                    Image {
                        anchors.centerIn: parent
                        anchors.horizontalCenterOffset: np.playing ? 0 : 1
                        width: 20; height: 20
                        sourceSize: Qt.size(40, 40)
                        source: "image://zm/icon/" + (np.playing ? "pause" : "play") + "/111111"
                    }
                    MouseArea { id: playMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                onClicked: np.togglePlay() }
                    ZmTip { text: "Tocar / pausar (espaço)"; shown: playMa.containsMouse }
                }
                ZmIconButton { kind: "next"; iconSize: 18; tip: "Próxima faixa"; onClicked: np.next() }
                ZmIconButton {
                    kind: "repeat"; iconSize: 17; tint: root.inkSoft
                    active: !!w("repeat").checked
                    tip: "Reprodução contínua"
                    onClicked: shell.setChecked("repeat", !w("repeat").checked)
                }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 10
                Text {
                    Layout.preferredWidth: 40
                    horizontalAlignment: Text.AlignRight
                    text: root.fmt(seek.dragging ? seek.dragValue : root.pos)
                    color: root.inkSoft; font.pixelSize: 11; font.family: "monospace"
                }
                ZmSlider {
                    id: seek
                    Layout.fillWidth: true
                    value: root.pos
                    maximum: Math.max(1, np.duration)
                    fill: root.ink
                    enabled: np.duration > 0
                    onMoved: function (v) { np.seek(Math.round(v)) }
                }
                Text {
                    Layout.preferredWidth: 40
                    text: root.fmt(np.duration)
                    color: root.inkSoft; font.pixelSize: 11; font.family: "monospace"
                }
            }
        }

        // ---- right: download queue strip + tools + volume ------------------------------------
        RowLayout {
            Layout.alignment: Qt.AlignVCenter
            spacing: 4

            Rectangle {   // active download queue (auto-hidden when idle, like the classic bar)
                id: queueStrip
                visible: w("queueBox").visible === true
                Layout.preferredHeight: 34
                Layout.preferredWidth: qRow.implicitWidth + 18
                Layout.rightMargin: 6
                radius: 17
                color: Qt.rgba(0.83, 0.69, 0.22, 0.10)
                border.color: Qt.rgba(0.83, 0.69, 0.22, 0.35)
                RowLayout {
                    id: qRow
                    anchors.centerIn: parent
                    spacing: 8
                    Rectangle {
                        id: qDot
                        Layout.preferredWidth: 9; Layout.preferredHeight: 9
                        radius: 4.5
                        color: w("qdot").color || root.gold
                        SequentialAnimation on opacity {
                            running: !!w("qdot").pulsing && !root.reducedMotion && queueStrip.visible
                            loops: Animation.Infinite
                            NumberAnimation { to: 0.25; duration: 350; easing.type: Easing.InOutSine }
                            NumberAnimation { to: 1.0; duration: 350; easing.type: Easing.InOutSine }
                            onRunningChanged: if (!running) qDot.opacity = 1
                        }
                    }
                    Text { text: w("speed").text || ""; color: root.ink; font.pixelSize: 11 }
                    Rectangle {
                        Layout.preferredWidth: 76; Layout.preferredHeight: 4
                        radius: 2
                        color: Qt.rgba(1, 1, 1, 0.14)
                        Rectangle {
                            height: parent.height; radius: 2; color: root.gold
                            width: parent.width * Math.max(0, Math.min(1, (w("progress").value || 0) / Math.max(1, w("progress").max || 100)))
                            Behavior on width { NumberAnimation { duration: root.reducedMotion ? 0 : 250 } }
                        }
                    }
                    ZmIconButton {
                        kind: shell.state.queuePaused ? "play" : "pause"
                        iconSize: 14
                        tip: shell.state.queuePaused ? "Retomar a fila" : "Pausar a fila"
                        onClicked: shell.click("qpause")
                    }
                    ZmIconButton { kind: "close"; iconSize: 14; tip: "Cancelar a fila atual"; onClicked: shell.run("cancelQueue") }
                }
            }

            ZmIconButton { kind: "sliders"; iconSize: 17; tint: root.inkSoft; tip: w("audio").tip || "Áudio"; onClicked: shell.click("audio") }
            Item {
                Layout.preferredWidth: sleepBtn.width + (sleepTxt.visible ? sleepTxt.implicitWidth + 2 : 0)
                Layout.preferredHeight: sleepBtn.height
                ZmIconButton {
                    id: sleepBtn
                    kind: "moon"; iconSize: 17; tint: root.inkSoft
                    active: !!w("sleep").checked
                    tip: w("sleep").tip || "Timer para dormir"
                    onClicked: shell.run("sleepMenu")
                }
                Text {
                    id: sleepTxt
                    visible: text !== ""
                    anchors.left: sleepBtn.right
                    anchors.verticalCenter: parent.verticalCenter
                    text: w("sleep").text || ""
                    color: root.gold; font.pixelSize: 11
                }
            }
            ZmIconButton { kind: "mini"; iconSize: 17; tint: root.inkSoft; tip: "Mini player flutuante (Ctrl+M)"; onClicked: shell.run("mini") }
            ZmIconButton { kind: "lyrics"; iconSize: 17; tint: root.inkSoft; tip: "Letras em tela cheia"; onClicked: shell.run("lyrics") }
            ZmIconButton { kind: "fullscreen"; iconSize: 17; tint: root.inkSoft; tip: "Player em tela cheia"; onClicked: shell.run("fullscreen") }
            ZmIconButton {
                kind: (w("vol").value || 0) === 0 ? "volume_mute" : "volume"
                iconSize: 17; tint: root.inkSoft
                tip: "Volume " + (w("vol").value || 0) + "%"
                onClicked: shell.run("muteToggle")
            }
            ZmSlider {
                Layout.preferredWidth: 88
                value: w("vol").value || 0
                maximum: 100
                live: true
                fill: root.gold
                onMoved: function (v) { shell.setValue("vol", Math.round(v)) }
            }
            Rectangle {   // quality pill
                visible: (w("quality").text || "") !== ""
                Layout.leftMargin: 6
                Layout.preferredHeight: 24
                Layout.preferredWidth: Math.min(170, qTxt.implicitWidth + 18)
                radius: 12
                color: Qt.rgba(0.83, 0.69, 0.22, 0.12)
                border.color: Qt.rgba(0.83, 0.69, 0.22, 0.45)
                Text {
                    id: qTxt
                    anchors.centerIn: parent
                    width: Math.min(implicitWidth, parent.width - 14)
                    text: w("quality").text || ""
                    color: root.gold
                    font.pixelSize: 10
                    font.weight: Font.DemiBold
                    font.letterSpacing: 0.4
                    elide: Text.ElideRight
                }
            }
        }
    }
}
