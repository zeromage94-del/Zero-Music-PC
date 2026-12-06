// Zero Music: "Tocando agora" (Qt Quick).
// A view over the existing player: every value comes from the `np` bridge and every action
// calls the same Python method as the classic screen. Original Zero Music design
// (black & gold, glass panels, blurred-cover backdrop).
import QtQuick
import QtQuick.Effects
import QtQuick.Layouts

Item {
    id: root
    focus: false

    // ---- design tokens ----------------------------------------------------------------------
    readonly property color gold: "#D4AF37"
    readonly property color ink: "#F2F0E8"
    readonly property color inkSoft: "#B8B5AC"
    readonly property color glass: Qt.rgba(1, 1, 1, 0.07)
    readonly property color glassHover: Qt.rgba(1, 1, 1, 0.14)
    readonly property color glassBorder: Qt.rgba(1, 1, 1, 0.14)
    readonly property bool reducedMotion: typeof zmReducedMotion !== "undefined" && zmReducedMotion

    // ---- bridge state (cached so JS does not convert lists every frame) ---------------------
    readonly property var s: np.state
    property var lyr: np.lyrics
    property var lyrMeta: np.lyricsMeta
    property var times: lyr.map(function (l) { return l.t })
    readonly property bool synced: !!lyrMeta.synced && times.length > 0 && times[0] >= 0
    readonly property string drawer: s.drawer || ""
    readonly property bool drawerOpen: drawer !== ""

    // Smooth position between player updates (refreshes at the monitor's rate).
    property real smoothPos: np.position
    FrameAnimation {
        running: np.playing && root.visible
        onTriggered: {
            var p = np.position + (Date.now() - np.positionWallMs)
            root.smoothPos = np.duration > 0 ? Math.min(p, np.duration) : p
        }
    }
    Connections {
        target: np
        function onPositionChanged() { if (!np.playing) root.smoothPos = np.position }
    }

    function activeIndex(pos) {
        if (!root.synced) return -1
        var eff = pos + (s.userOffset || 0) + (lyrMeta.fileOffset || 0) + np.lineLeadMs
        var lo = 0, hi = times.length
        while (lo < hi) { var mid = (lo + hi) >> 1; if (times[mid] <= eff) lo = mid + 1; else hi = mid }
        return lo - 1
    }
    property int activeLine: activeIndex(smoothPos)

    function fmt(ms) {
        ms = Math.max(0, Math.floor(ms / 1000))
        var m = Math.floor(ms / 60), sec = ms % 60
        return m + ":" + (sec < 10 ? "0" : "") + sec
    }
    function hex(c) { return c.toString().replace("#", "").slice(-6) }
    function icon(kind, c) { return "image://zm/icon/" + kind + "/" + hex(c) }
    function esc(t) { return String(t).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;") }

    // ---- reusable pieces --------------------------------------------------------------------
    component CrossImage: Item {
        id: ci
        property string source: ""
        property size srcSize: Qt.size(512, 512)
        property bool useA: true
        readonly property bool ready: (useA ? a.status : b.status) === Image.Ready
        Image { id: a; anchors.fill: parent; fillMode: Image.PreserveAspectCrop; sourceSize: ci.srcSize; cache: false
                opacity: ci.useA ? 1 : 0; Behavior on opacity { NumberAnimation { duration: root.reducedMotion ? 0 : 450 } } }
        Image { id: b; anchors.fill: parent; fillMode: Image.PreserveAspectCrop; sourceSize: ci.srcSize; cache: false
                opacity: ci.useA ? 0 : 1; Behavior on opacity { NumberAnimation { duration: root.reducedMotion ? 0 : 450 } } }
        onSourceChanged: {
            if (useA) b.source = source; else a.source = source
            useA = !useA
        }
    }

    component RoundedImage: Item {
        id: ri
        property string source: ""
        property real radius: 8
        property string placeholder: "♫"
        Rectangle { anchors.fill: parent; radius: ri.radius; color: Qt.rgba(1, 1, 1, 0.08)
            Text { anchors.centerIn: parent; text: ri.placeholder; color: root.gold; font.pixelSize: parent.height * 0.4; visible: img.status !== Image.Ready } }
        Image { id: img; anchors.fill: parent; source: ri.source; asynchronous: true; fillMode: Image.PreserveAspectCrop
                sourceSize: Qt.size(ri.width * 2, ri.height * 2); visible: false }
        Item { id: msk; anchors.fill: parent; layer.enabled: true; visible: false
            Rectangle { anchors.fill: parent; radius: ri.radius; color: "black" } }
        MultiEffect { anchors.fill: parent; source: img; visible: img.status === Image.Ready
                      maskEnabled: true; maskSource: msk; maskThresholdMin: 0.5; maskSpreadAtMin: 1.0 }
    }

    component IconBtn: Item {
        id: ib
        property string kind: "play"
        property color tint: root.ink
        property bool active: false
        property int iconSize: 22
        property string tip: ""
        signal clicked()
        width: iconSize + 20; height: width
        Rectangle { anchors.fill: parent; radius: width / 2
            color: ma.pressed ? Qt.rgba(1, 1, 1, 0.20) : (ma.containsMouse ? Qt.rgba(1, 1, 1, 0.12) : "transparent")
            Behavior on color { ColorAnimation { duration: 120 } } }
        Image { anchors.centerIn: parent; width: ib.iconSize; height: ib.iconSize
                sourceSize: Qt.size(ib.iconSize * 2, ib.iconSize * 2)
                source: root.icon(ib.kind, ib.active ? root.gold : ib.tint) }
        scale: ma.pressed ? 0.9 : 1.0
        Behavior on scale { NumberAnimation { duration: 90 } }
        MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: ib.clicked() }
        ToolTipLite { text: ib.tip; shown: ma.containsMouse && ib.tip !== "" }
    }

    component ToolTipLite: Rectangle {
        property string text: ""
        property bool shown: false
        visible: opacity > 0
        opacity: shown ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 150 } }
        z: 100
        anchors.bottom: parent.top; anchors.bottomMargin: 6; anchors.horizontalCenter: parent.horizontalCenter
        width: tt.implicitWidth + 16; height: tt.implicitHeight + 8; radius: 6
        color: "#E61b1c1f"; border.color: root.glassBorder
        Text { id: tt; anchors.centerIn: parent; text: parent.text; color: root.ink; font.pixelSize: 11 }
    }

    component Pill: Rectangle {
        id: pill
        property string text: ""
        property string kind: ""
        property bool checked: false
        signal clicked()
        height: 34; radius: 17
        width: row.implicitWidth + 28
        color: checked ? Qt.rgba(0.83, 0.69, 0.22, 0.22) : (pma.containsMouse ? root.glassHover : root.glass)
        border.width: 1
        border.color: checked ? Qt.rgba(0.83, 0.69, 0.22, 0.6) : root.glassBorder
        Behavior on color { ColorAnimation { duration: 140 } }
        Row { id: row; anchors.centerIn: parent; spacing: 6
            Image { visible: pill.kind !== ""; width: 16; height: 16; anchors.verticalCenter: parent.verticalCenter
                    sourceSize: Qt.size(32, 32); source: pill.kind !== "" ? root.icon(pill.kind, pill.checked ? root.gold : root.ink) : "" }
            Text { text: pill.text; color: pill.checked ? root.gold : root.ink; font.pixelSize: 13; font.weight: Font.DemiBold
                   anchors.verticalCenter: parent.verticalCenter }
        }
        MouseArea { id: pma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: pill.clicked() }
    }

    component SeekBar: Item {
        id: sb
        property real value: 0
        property real maximum: 1
        property bool live: false          // emit while dragging (volume) or only on release (seek)
        property color fill: root.ink
        signal moved(real v)
        readonly property bool dragging: sma.pressed
        property real dragValue: 0
        readonly property real shown: dragging ? dragValue : value
        height: 24
        function valueAt(x) { return Math.max(0, Math.min(1, x / Math.max(1, width))) * maximum }
        Rectangle {
            id: track
            anchors.verticalCenter: parent.verticalCenter
            width: parent.width; height: (sma.containsMouse || sma.pressed) ? 7 : 4; radius: height / 2
            color: Qt.rgba(1, 1, 1, 0.18)
            Behavior on height { NumberAnimation { duration: 120 } }
            Rectangle { height: parent.height; radius: parent.radius; color: sb.fill
                        width: parent.width * Math.max(0, Math.min(1, sb.shown / Math.max(1, sb.maximum))) }
        }
        Rectangle {
            width: 14; height: 14; radius: 7; color: root.ink
            anchors.verticalCenter: parent.verticalCenter
            x: track.width * Math.max(0, Math.min(1, sb.shown / Math.max(1, sb.maximum))) - width / 2
            opacity: (sma.containsMouse || sma.pressed) ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: 120 } }
        }
        MouseArea {
            id: sma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
            onPressed: function (m) { sb.dragValue = sb.valueAt(m.x); if (sb.live) sb.moved(sb.dragValue) }
            onPositionChanged: function (m) { if (pressed) { sb.dragValue = sb.valueAt(m.x); if (sb.live) sb.moved(sb.dragValue) } }
            onReleased: function (m) { sb.dragValue = sb.valueAt(m.x); sb.moved(sb.dragValue) }
        }
    }

    component GlassPanel: Rectangle {
        radius: 22
        color: Qt.rgba(0.04, 0.04, 0.05, 0.42)
        border.color: root.glassBorder
        border.width: 1
        Rectangle {   // soft top highlight, like light hitting glass
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 1 }
            height: 60; radius: parent.radius
            gradient: Gradient {
                GradientStop { position: 0.0; color: Qt.rgba(1, 1, 1, 0.07) }
                GradientStop { position: 1.0; color: Qt.rgba(1, 1, 1, 0.0) }
            }
        }
    }

    // ---- backdrop: blurred cover + tint ------------------------------------------------------
    Rectangle { anchors.fill: parent; color: "#08080a" }
    CrossImage {
        id: bgCover
        anchors.fill: parent
        source: s.cover || ""
        srcSize: Qt.size(40, 40)          // tiny on purpose: scaling up is part of the blur
        visible: false
        layer.enabled: true
        layer.smooth: true
    }
    MultiEffect {
        anchors.fill: parent
        source: bgCover
        visible: (s.cover || "") !== ""
        blurEnabled: true; blurMax: 64; blur: 1.0
        saturation: 0.2; brightness: -0.12
    }
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0.0; color: Qt.rgba(Qt.color(s.tint || "#2a2418").r, Qt.color(s.tint || "#2a2418").g, Qt.color(s.tint || "#2a2418").b, 0.45) }
            GradientStop { position: 0.55; color: Qt.rgba(0.03, 0.03, 0.04, 0.62) }
            GradientStop { position: 1.0; color: Qt.rgba(0.02, 0.02, 0.03, 0.92) }
        }
    }

    // ---- top bar ---------------------------------------------------------------------------
    RowLayout {
        id: topBar
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 20 }
        spacing: 10
        Pill { text: "Voltar"; kind: "chevron_left"; onClicked: np.back() }
        Rectangle {
            visible: (s.badge || "") !== ""
            height: 28; radius: 14; width: badgeTxt.implicitWidth + 24
            color: Qt.rgba(0, 0, 0, 0.28); border.color: root.glassBorder
            Text { id: badgeTxt; anchors.centerIn: parent; text: s.badge || ""; color: Qt.rgba(1, 1, 1, 0.86)
                   font.pixelSize: 11; font.weight: Font.Bold; font.letterSpacing: 0.6 }
        }
        Item { Layout.fillWidth: true }
        Rectangle {   // segmented control
            height: 38; radius: 19; color: root.glass; border.color: root.glassBorder
            width: seg.implicitWidth + 8
            Row {
                id: seg; anchors.centerIn: parent; spacing: 2
                Repeater {
                    model: [{ m: "lyrics", t: "Letras", k: "lyrics" }, { m: "similar", t: "Semelhantes", k: "list" },
                            { m: "credits", t: "Créditos", k: "tag" }]
                    delegate: Rectangle {
                        required property var modelData
                        readonly property bool on: root.drawer === modelData.m
                        height: 32; radius: 16; width: segRow.implicitWidth + 24
                        color: on ? Qt.rgba(1, 1, 1, 0.16) : (sgm.containsMouse ? Qt.rgba(1, 1, 1, 0.07) : "transparent")
                        Behavior on color { ColorAnimation { duration: 150 } }
                        Row { id: segRow; anchors.centerIn: parent; spacing: 6
                            Image { width: 15; height: 15; sourceSize: Qt.size(30, 30); anchors.verticalCenter: parent.verticalCenter
                                    source: root.icon(modelData.k, parent.parent.on ? root.gold : root.ink) }
                            Text { text: modelData.t; color: parent.parent.on ? root.gold : root.ink; font.pixelSize: 13
                                   font.weight: Font.DemiBold; anchors.verticalCenter: parent.verticalCenter } }
                        MouseArea { id: sgm; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    onClicked: np.openDrawer(modelData.m) }
                    }
                }
            }
        }
        Pill { text: "EQ: " + (s.eq ? s.eq.replace(/^EQ:\s*/, "") : "Flat"); kind: "sliders"; onClicked: np.cycleEq() }
        Pill { text: ".m3u8"; kind: "list"; onClicked: np.exportM3u() }
    }

    // ---- main area ---------------------------------------------------------------------------
    Item {
        id: main
        anchors { left: parent.left; right: parent.right; top: topBar.bottom; bottom: parent.bottom
                  leftMargin: 28; rightMargin: 28; topMargin: 12; bottomMargin: 18 }

        // player column
        Item {
            id: playerCol
            anchors { left: parent.left; top: parent.top; bottom: parent.bottom }
            width: root.drawerOpen ? Math.max(380, main.width * 0.44) : main.width
            Behavior on width { enabled: !root.reducedMotion; NumberAnimation { duration: 320; easing.type: Easing.OutCubic } }

            readonly property real coverSize: Math.max(180, Math.min(width * 0.78, height - 250, 540))

            ColumnLayout {
                anchors.centerIn: parent
                width: Math.min(parent.width, Math.max(playerCol.coverSize, 420))
                spacing: 14

                Item {   // cover with shadow, rounded corners and play/pause "breathing"
                    id: coverBox
                    objectName: "coverBox"
                    Layout.alignment: Qt.AlignHCenter
                    Layout.preferredWidth: playerCol.coverSize
                    Layout.preferredHeight: playerCol.coverSize
                    scale: np.playing ? 1.0 : 0.9
                    Behavior on scale { enabled: !root.reducedMotion; NumberAnimation { duration: 520; easing.type: Easing.OutBack } }
                    Rectangle { id: shadowSrc; anchors.fill: parent; radius: 18; color: "#000000"; visible: false; layer.enabled: true }
                    MultiEffect { anchors.fill: parent; source: shadowSrc; shadowEnabled: true; shadowBlur: 1.0
                                  shadowOpacity: 0.55; shadowVerticalOffset: 16; shadowColor: "#000000"; autoPaddingEnabled: true }
                    Item {
                        id: coverClip; objectName: "coverClip"; anchors.fill: parent; visible: false; layer.enabled: true
                        Rectangle { anchors.fill: parent; color: "#17171b"
                            Text { anchors.centerIn: parent; text: "♦"; color: root.gold; font.pixelSize: parent.height * 0.2 } }
                        CrossImage { anchors.fill: parent; source: s.cover || ""; srcSize: Qt.size(1024, 1024) }
                    }
                    Item { id: coverMask; anchors.fill: parent; layer.enabled: true; visible: false
                        Rectangle { anchors.fill: parent; radius: 18; color: "black" } }
                    MultiEffect { anchors.fill: parent; source: coverClip; maskEnabled: true; maskSource: coverMask
                                  maskThresholdMin: 0.5; maskSpreadAtMin: 1.0 }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.topMargin: 6
                    spacing: 2
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 2
                            Text { Layout.fillWidth: true; text: s.title || "Nenhuma faixa tocando"; color: root.ink
                                   font.pixelSize: 22; font.weight: Font.Black; elide: Text.ElideRight }
                            Text { Layout.fillWidth: true; text: s.artist || ""; color: root.inkSoft; font.pixelSize: 15
                                   elide: Text.ElideRight }
                        }
                        IconBtn { kind: s.favorite ? "heart_filled" : "heart"; active: !!s.favorite; iconSize: 22
                                  tip: s.favorite ? "Tirar dos favoritos" : "Favoritar"; onClicked: np.toggleFavorite() }
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 0
                    SeekBar {
                        id: seek
                        Layout.fillWidth: true
                        maximum: Math.max(1, np.duration)
                        value: root.smoothPos
                        onMoved: function (v) { np.seek(Math.round(v)); root.smoothPos = v }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Text { text: root.fmt(seek.shown); color: root.inkSoft; font.pixelSize: 11; font.family: "monospace" }
                        Item { Layout.fillWidth: true }
                        Text { text: s.quality || ""; color: Qt.rgba(0.83, 0.69, 0.22, 0.85); font.pixelSize: 10; font.weight: Font.Bold
                               font.letterSpacing: 0.8 }
                        Item { Layout.fillWidth: true }
                        Text { text: "-" + root.fmt(Math.max(0, np.duration - seek.shown)); color: root.inkSoft; font.pixelSize: 11
                               font.family: "monospace" }
                    }
                }

                RowLayout {   // transport
                    Layout.alignment: Qt.AlignHCenter
                    spacing: 18
                    IconBtn { kind: "shuffle"; active: !!s.shuffle; tip: "Aleatório"; onClicked: np.setShuffle(!s.shuffle) }
                    IconBtn { kind: "prev"; iconSize: 28; tip: "Anterior"; onClicked: np.previous() }
                    Item {
                        width: 68; height: 68
                        Rectangle { anchors.fill: parent; radius: 34; color: root.ink
                                    scale: pma.pressed ? 0.92 : (pma.containsMouse ? 1.05 : 1.0)
                                    Behavior on scale { NumberAnimation { duration: 120 } } }
                        Image { anchors.centerIn: parent; width: 28; height: 28; sourceSize: Qt.size(56, 56)
                                source: root.icon(np.playing ? "pause" : "play", "#111111") }
                        MouseArea { id: pma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    onClicked: np.togglePlay() }
                    }
                    IconBtn { kind: "next"; iconSize: 28; tip: "Próxima"; onClicked: np.next() }
                    IconBtn { kind: "repeat"; active: !!s.repeat; tip: "Repetir"; onClicked: np.setRepeat(!s.repeat) }
                }

                RowLayout {   // volume
                    Layout.alignment: Qt.AlignHCenter
                    Layout.preferredWidth: Math.min(320, parent.width)
                    spacing: 8
                    Image { width: 16; height: 16; sourceSize: Qt.size(32, 32); source: root.icon("volume_mute", root.inkSoft) }
                    SeekBar { Layout.fillWidth: true; maximum: 100; value: s.volume || 0; live: true; fill: root.inkSoft
                              onMoved: function (v) { np.setVolume(Math.round(v)) } }
                    Image { width: 16; height: 16; sourceSize: Qt.size(32, 32); source: root.icon("volume", root.inkSoft) }
                }
            }
        }

        // drawer (lyrics / similar / credits)
        GlassPanel {
            id: drawerPanel
            anchors { right: parent.right; top: parent.top; bottom: parent.bottom }
            width: main.width - playerCol.width - 28
            visible: width > 40
            opacity: root.drawerOpen ? 1 : 0
            Behavior on opacity { enabled: !root.reducedMotion; NumberAnimation { duration: 260 } }

            RowLayout {
                id: drawerHead
                anchors { left: parent.left; right: parent.right; top: parent.top; margins: 16 }
                Text {
                    text: root.drawer === "lyrics" ? "Letra" : (root.drawer === "similar" ? "Músicas semelhantes" : "Créditos")
                    color: root.ink; font.pixelSize: 18; font.weight: Font.Black
                }
                Item { Layout.fillWidth: true }
                IconBtn { kind: "close"; iconSize: 16; tip: "Fechar"; onClicked: np.openDrawer(root.drawer) }
            }

            // --- lyrics -------------------------------------------------------------------
            Item {
                id: lyricsPane
                visible: root.drawer === "lyrics"
                anchors { left: parent.left; right: parent.right; top: drawerHead.bottom; bottom: syncBar.visible ? syncBar.top : parent.bottom
                          margins: 8 }

                Text {
                    anchors.centerIn: parent
                    width: parent.width - 40
                    visible: root.lyr.length === 0
                    horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap
                    text: root.lyrMeta.message || "Letra não disponível para esta faixa."
                    color: Qt.rgba(0.6, 0.6, 0.6, 0.9); font.pixelSize: 20; font.weight: Font.Bold
                }

                ListView {
                    id: lyricsList
                    anchors.fill: parent
                    clip: true
                    model: root.lyr
                    spacing: 18
                    boundsBehavior: Flickable.StopAtBounds
                    property real userUntil: 0
                    header: Item { width: 1; height: lyricsList.height * 0.38 }
                    footer: Item { width: 1; height: lyricsList.height * 0.55 }
                    onMovementStarted: userUntil = Date.now() + 6000
                    NumberAnimation { id: scrollAnim; target: lyricsList; property: "contentY"; duration: 420; easing.type: Easing.OutCubic }

                    function follow(i) {
                        if (i < 0 || Date.now() < userUntil || moving) return
                        var from = contentY
                        positionViewAtIndex(i, ListView.Center)
                        var to = contentY - height * 0.07
                        contentY = from
                        if (root.reducedMotion) { contentY = to; return }
                        scrollAnim.stop(); scrollAnim.from = from; scrollAnim.to = to; scrollAnim.start()
                    }
                    Connections { target: root; function onActiveLineChanged() { lyricsList.follow(root.activeLine) } }

                    delegate: Item {
                        id: line
                        required property var modelData
                        required property int index
                        readonly property bool isActive: index === root.activeLine
                        readonly property int dist: index - root.activeLine
                        width: lyricsList.width
                        height: col.implicitHeight
                        Column {
                            id: col
                            x: 18; width: parent.width - 36
                            spacing: 4
                            Text {
                                width: parent.width
                                wrapMode: Text.Wrap
                                textFormat: Text.StyledText
                                font.pixelSize: root.synced ? 26 : 21
                                font.weight: line.isActive ? Font.Black : Font.Bold
                                transformOrigin: Item.Left
                                scale: line.isActive ? 1.08 : 1.0
                                Behavior on scale { enabled: !root.reducedMotion; NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
                                color: !root.synced ? Qt.rgba(0.95, 0.94, 0.91, 0.88)
                                     : line.isActive ? root.gold
                                     : line.dist < 0 ? Qt.rgba(0.57, 0.57, 0.57, 0.55)
                                     : line.dist <= 2 ? Qt.rgba(0.95, 0.94, 0.91, 0.80)
                                     : Qt.rgba(0.95, 0.94, 0.91, 0.42)
                                Behavior on color { enabled: !root.reducedMotion; ColorAnimation { duration: 260 } }
                                text: {
                                    var w = line.modelData.words
                                    if (!line.isActive || !w || w.length === 0) return root.esc(line.modelData.text)
                                    var eff = root.smoothPos + (root.s.userOffset || 0) + (root.lyrMeta.fileOffset || 0)
                                    var out = ""
                                    for (var k = 0; k < w.length; k++)
                                        out += '<font color="' + (w[k].s <= eff ? "#D4AF37" : "#9a978f") + '">' + root.esc(w[k].t) + "</font>"
                                    return out
                                }
                            }
                            Text { visible: text !== ""; width: parent.width; wrapMode: Text.Wrap; text: line.modelData.romaji || ""
                                   color: Qt.rgba(0.78, 0.78, 0.75, 0.8); font.pixelSize: 15; font.weight: Font.DemiBold }
                            Text { visible: text !== ""; width: parent.width; wrapMode: Text.Wrap; text: line.modelData.transl || ""
                                   color: Qt.rgba(0.83, 0.69, 0.22, 0.8); font.pixelSize: 15; font.weight: Font.DemiBold }
                        }
                        MouseArea {
                            anchors.fill: parent
                            enabled: line.modelData.t >= 0
                            cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                            onClicked: { lyricsList.userUntil = 0; np.seekLyric(line.modelData.t) }
                        }
                    }
                }
            }

            Flow {   // lyrics sync / pronunciation / translation / card
                id: syncBar
                visible: root.drawer === "lyrics" && !!s.syncVisible
                anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 14 }
                spacing: 6
                Repeater {
                    model: [{ t: "−0.5 s", d: -500 }, { t: "−0.1", d: -100 }, { t: "+0.1", d: 100 }, { t: "+0.5 s", d: 500 }]
                    delegate: Pill { required property var modelData; height: 30; text: modelData.t; onClicked: np.nudgeOffset(modelData.d) }
                }
                Text { height: 30; verticalAlignment: Text.AlignVCenter; leftPadding: 6; rightPadding: 6
                       text: s.syncLabel || ""; color: root.gold; font.pixelSize: 12; font.weight: Font.Bold }
                Pill { height: 30; text: "Restaurar"; onClicked: np.resetOffset() }
                Pill { height: 30; text: "Pronúncia"; visible: !!s.romajiAvailable; checked: !!s.romajiOn; onClicked: np.setRomaji(!s.romajiOn) }
                Pill { height: 30; text: "Traduzir"; checked: !!s.translOn; onClicked: np.setTranslation(!s.translOn) }
                Pill { height: 30; text: "Cartão"; kind: "send"; onClicked: np.lyricsCard() }
            }

            // --- similar ------------------------------------------------------------------
            ColumnLayout {
                visible: root.drawer === "similar"
                anchors { left: parent.left; right: parent.right; top: drawerHead.bottom; bottom: parent.bottom; margins: 14 }
                spacing: 10
                Rectangle {
                    visible: !!s.radioVisible
                    Layout.fillWidth: true; height: 64; radius: 14
                    color: Qt.rgba(0, 0, 0, 0.3); border.color: root.glassBorder
                    RowLayout {
                        anchors { fill: parent; margins: 10 }
                        spacing: 10
                        RoundedImage { width: 44; height: 44; radius: 8; source: s.cover || "" }
                        ColumnLayout {
                            Layout.fillWidth: true; spacing: 2
                            Text { Layout.fillWidth: true; text: s.radioTitle || "Música e Rádio"; color: root.ink; font.pixelSize: 14
                                   font.weight: Font.Black; elide: Text.ElideRight }
                            Text { Layout.fillWidth: true; text: s.radioSub || ""; color: root.inkSoft; font.pixelSize: 12; elide: Text.ElideRight }
                        }
                    }
                }
                ListView {
                    Layout.fillWidth: true; Layout.fillHeight: true
                    clip: true; spacing: 2
                    model: np.similar
                    delegate: Rectangle {
                        id: srow
                        required property var modelData
                        width: ListView.view.width; height: modelData.kind === "track" ? 58 : 44
                        radius: 10
                        color: sma2.containsMouse ? Qt.rgba(1, 1, 1, 0.08) : "transparent"
                        Behavior on color { ColorAnimation { duration: 120 } }
                        MouseArea { id: sma2; anchors.fill: parent; hoverEnabled: true
                                    cursorShape: srow.modelData.canPlay ? Qt.PointingHandCursor : Qt.ArrowCursor
                                    onDoubleClicked: if (srow.modelData.canPlay) np.playSimilar(srow.modelData.row) }
                        RowLayout {
                            anchors { fill: parent; leftMargin: 8; rightMargin: 4 }
                            spacing: 10
                            RoundedImage { visible: srow.modelData.kind === "track"; width: 42; height: 42; radius: 7
                                           source: srow.modelData.cover || "" }
                            ColumnLayout {
                                Layout.fillWidth: true; spacing: 1
                                Text { Layout.fillWidth: true; text: srow.modelData.title; elide: Text.ElideRight
                                       color: srow.modelData.kind === "track" ? root.ink : root.inkSoft
                                       font.pixelSize: 13; font.weight: srow.modelData.kind === "track" ? Font.Bold : Font.Normal }
                                Text { Layout.fillWidth: true; visible: text !== ""; text: srow.modelData.artist; color: root.inkSoft
                                       font.pixelSize: 11; elide: Text.ElideRight }
                            }
                            IconBtn { visible: srow.modelData.canPlay; kind: "play"; iconSize: 16; tip: "Tocar"
                                      onClicked: np.playSimilar(srow.modelData.row) }
                            IconBtn { visible: srow.modelData.kind === "track"; kind: "download"; iconSize: 16; tip: "Baixar em FLAC"
                                      onClicked: np.queueSimilar(srow.modelData.row) }
                        }
                    }
                }
                Rectangle {
                    visible: !!s.dlSimilarVisible
                    Layout.fillWidth: true; height: 42; radius: 21
                    color: dma.containsMouse ? "#E5C04A" : root.gold
                    Behavior on color { ColorAnimation { duration: 120 } }
                    Row { anchors.centerIn: parent; spacing: 8
                        Image { width: 16; height: 16; sourceSize: Qt.size(32, 32); anchors.verticalCenter: parent.verticalCenter
                                source: root.icon("download", "#111111") }
                        Text { text: "Baixar semelhantes (FLAC)"; color: "#111111"; font.pixelSize: 13; font.weight: Font.Bold
                               anchors.verticalCenter: parent.verticalCenter } }
                    MouseArea { id: dma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                onClicked: np.downloadSimilar() }
                }
            }

            // --- credits ------------------------------------------------------------------
            Flickable {
                visible: root.drawer === "credits"
                anchors { left: parent.left; right: parent.right; top: drawerHead.bottom; bottom: parent.bottom; margins: 18 }
                clip: true
                contentHeight: creditsText.implicitHeight
                Text {
                    id: creditsText
                    width: parent.width
                    wrapMode: Text.Wrap
                    textFormat: Text.RichText
                    text: s.credits || ""
                    color: root.ink
                    font.pixelSize: 14
                    lineHeight: 1.3
                }
            }
        }
    }
}
