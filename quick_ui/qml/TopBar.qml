// Zero Music: top bar (Qt Quick). The search field writes into the classic omnibar and submits
// through it, so search, link detection and downloads keep using the same code.
import QtQuick
import QtQuick.Layouts

Item {
    id: root
    readonly property color gold: "#D4AF37"
    readonly property color ink: "#F2F0E8"
    readonly property color inkSoft: "#A9A69D"
    readonly property bool reducedMotion: typeof zmReducedMotion !== "undefined" && zmReducedMotion
    readonly property var st: shell.state
    function w(name) { return st[name] || ({}) }

    Connections {
        target: shell
        function onStateChanged() {
            var t = root.w("omni").text
            if (t !== undefined && t !== field.text) field.text = t
        }
        function onFocusRequested(name) {
            if (name === "omni") { field.forceActiveFocus(); field.selectAll() }
        }
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 10
        anchors.rightMargin: 10
        spacing: 8

        Rectangle {   // back / forward pill
            Layout.preferredHeight: 36
            Layout.preferredWidth: navRow.implicitWidth + 6
            radius: 18
            color: Qt.rgba(1, 1, 1, 0.06)
            border.color: Qt.rgba(1, 1, 1, 0.08)
            Row {
                id: navRow
                anchors.centerIn: parent
                spacing: 0
                ZmIconButton { kind: "chevron_left"; iconSize: 18; tip: "Voltar"; tipBelow: true
                               enabledLook: w("back").enabled !== false; onClicked: shell.click("back") }
                ZmIconButton { kind: "chevron_right"; iconSize: 18; tip: "Avançar"; tipBelow: true
                               enabledLook: w("forward").enabled !== false; onClicked: shell.click("forward") }
            }
        }
        ZmIconButton {
            kind: "home"; iconSize: 17; tip: "Início"; tipBelow: true
            hoverFill: Qt.rgba(1, 1, 1, 0.14)
            onClicked: shell.run("home")
        }

        // ---- search / link field ----------------------------------------------------------------
        Rectangle {
            id: searchBox
            Layout.fillWidth: true
            Layout.preferredHeight: 38
            radius: 19
            color: field.activeFocus ? Qt.rgba(1, 1, 1, 0.10) : (searchMa.containsMouse ? Qt.rgba(1, 1, 1, 0.08) : Qt.rgba(1, 1, 1, 0.06))
            border.color: field.activeFocus ? Qt.rgba(0.83, 0.69, 0.22, 0.65) : Qt.rgba(1, 1, 1, 0.10)
            border.width: field.activeFocus ? 1.5 : 1
            Behavior on color { ColorAnimation { duration: 140 } }
            Behavior on border.color { ColorAnimation { duration: 140 } }
            MouseArea { id: searchMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.IBeamCursor
                        onClicked: field.forceActiveFocus() }
            Image {
                id: searchIcon
                anchors.left: parent.left
                anchors.leftMargin: 14
                anchors.verticalCenter: parent.verticalCenter
                width: 16; height: 16
                sourceSize: Qt.size(32, 32)
                source: "image://zm/icon/search/" + (field.activeFocus ? "D4AF37" : "8a877f")
            }
            TextInput {
                id: field
                anchors.left: searchIcon.right
                anchors.leftMargin: 10
                anchors.right: clearBtn.visible ? clearBtn.left : parent.right
                anchors.rightMargin: 10
                anchors.verticalCenter: parent.verticalCenter
                color: root.ink
                selectionColor: Qt.rgba(0.83, 0.69, 0.22, 0.45)
                selectedTextColor: "#ffffff"
                font.pixelSize: 13
                clip: true
                selectByMouse: true
                onTextEdited: shell.setText("omni", text)
                Keys.onReturnPressed: shell.submit("omni")
                Keys.onEnterPressed: shell.submit("omni")
                Keys.onEscapePressed: { text = ""; shell.setText("omni", ""); focus = false }
                Text {
                    anchors.fill: parent
                    verticalAlignment: Text.AlignVCenter
                    visible: field.text === ""
                    text: w("omni").placeholder || "Busca TIDAL ou cole um link para baixar"
                    color: "#77746c"
                    font.pixelSize: 13
                    elide: Text.ElideRight
                }
            }
            ZmIconButton {
                id: clearBtn
                visible: field.text !== ""
                anchors.right: parent.right
                anchors.rightMargin: 6
                anchors.verticalCenter: parent.verticalCenter
                kind: "close"; iconSize: 13; tint: root.inkSoft; tip: "Limpar"; tipBelow: true
                onClicked: { field.text = ""; shell.setText("omni", ""); field.forceActiveFocus() }
            }
        }

        ZmButton { primary: true; kind: "download"; text: "Ir / Baixar"; tip: "Buscar ou baixar o que está no campo (Enter)"; tipBelow: true
                   onClicked: shell.submit("omni") }
        ZmButton { kind: "folder"; text: "Pasta"; tip: "Escolher a pasta onde os downloads serão salvos"; tipBelow: true
                   onClicked: shell.run("folder") }

        Rectangle {   // live status dot (TIDAL / downloads / playback)
            id: dot
            Layout.preferredWidth: 10; Layout.preferredHeight: 10
            Layout.leftMargin: 4
            radius: 5
            color: w("status").color || "#10b981"
            Rectangle {
                anchors.centerIn: parent
                width: parent.width * 2.2; height: width; radius: width / 2
                color: "transparent"
                border.color: dot.color
                border.width: 1
                opacity: 0
                SequentialAnimation on opacity {
                    running: !!root.w("status").pulsing && !root.reducedMotion
                    loops: Animation.Infinite
                    NumberAnimation { from: 0.7; to: 0; duration: 900; easing.type: Easing.OutCubic }
                    PauseAnimation { duration: 200 }
                }
            }
            MouseArea { id: dotMa; anchors.fill: parent; anchors.margins: -6; hoverEnabled: true }
            ZmTip { text: w("status").tip || ""; shown: dotMa.containsMouse; below: true }
        }
        ZmButton {
            kind: "key"
            text: w("tidal").text || "Conectar TIDAL"
            tip: w("tidal").tip || ""
            tipBelow: true
            Layout.maximumWidth: 260
            onClicked: shell.click("tidal")
        }
        ZmIconButton {
            kind: "settings"; iconSize: 17; tip: "Configurações"; tipBelow: true
            hoverFill: Qt.rgba(1, 1, 1, 0.14)
            onClicked: shell.run("settings")
        }
    }
}
