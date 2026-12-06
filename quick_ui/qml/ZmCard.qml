// Cover card (album / playlist / station). Lifts on hover and shows a play button.
import QtQuick
import QtQuick.Effects

Item {
    id: card
    property string source: ""
    property string title: ""
    property string subtitle: ""
    property string tip: ""
    property int size: 168
    property bool round: false          // artists get round covers
    property bool showPlay: true
    signal clicked()
    signal playClicked()
    width: size
    height: size + 52

    readonly property bool hovered: ma.containsMouse || playMa.containsMouse

    Item {
        id: art
        width: card.size; height: card.size
        y: card.hovered ? -4 : 0
        Behavior on y { NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }

        RectangularShadow {
            anchors.fill: coverBg
            radius: coverBg.radius
            blur: card.hovered ? 26 : 14
            spread: 0
            offset.y: card.hovered ? 10 : 5
            color: Qt.rgba(0, 0, 0, card.hovered ? 0.6 : 0.4)
            Behavior on blur { NumberAnimation { duration: 160 } }
        }
        Rectangle {
            id: coverBg
            anchors.fill: parent
            radius: card.round ? width / 2 : 10
            color: "#17161a"
        }
        Image {
            id: img
            anchors.fill: parent
            source: card.source
            sourceSize: Qt.size(card.size * 2, card.size * 2)
            fillMode: Image.PreserveAspectCrop
            asynchronous: false
            visible: false
            layer.enabled: true
        }
        Rectangle { id: mask; anchors.fill: parent; radius: coverBg.radius; visible: false; layer.enabled: true }
        MultiEffect {
            anchors.fill: parent
            source: img
            maskEnabled: true
            maskSource: mask
            visible: img.status === Image.Ready
            brightness: card.hovered ? -0.08 : 0
        }
        Rectangle {   // hairline border
            anchors.fill: parent
            radius: coverBg.radius
            color: "transparent"
            border.color: card.hovered ? Qt.rgba(0.83, 0.69, 0.22, 0.55) : Qt.rgba(1, 1, 1, 0.07)
            Behavior on border.color { ColorAnimation { duration: 160 } }
        }
        Rectangle {   // play button
            visible: card.showPlay
            width: 42; height: 42; radius: 21
            anchors.right: parent.right; anchors.bottom: parent.bottom
            anchors.margins: card.round ? card.size * 0.12 : 10
            color: playMa.pressed ? "#B8962E" : "#D4AF37"
            opacity: card.hovered ? 1 : 0
            scale: card.hovered ? 1 : 0.7
            Behavior on opacity { NumberAnimation { duration: 150 } }
            Behavior on scale { NumberAnimation { duration: 180; easing.type: Easing.OutBack } }
            Image {
                anchors.centerIn: parent; anchors.horizontalCenterOffset: 1
                width: 18; height: 18; sourceSize: Qt.size(36, 36)
                source: "image://zm/icon/play/141414"
            }
            MouseArea { id: playMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: card.playClicked() }
        }
    }
    MouseArea {
        id: ma
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        z: -1
        onClicked: card.clicked()
    }
    Column {
        anchors.top: art.bottom
        anchors.topMargin: 8
        width: parent.width
        spacing: 2
        Text {
            width: parent.width
            text: card.title
            color: "#F2F0E8"
            font.pixelSize: 13
            font.weight: Font.DemiBold
            elide: Text.ElideRight
            horizontalAlignment: card.round ? Text.AlignHCenter : Text.AlignLeft
        }
        Text {
            width: parent.width
            text: card.subtitle
            color: "#9a978e"
            font.pixelSize: 11
            elide: Text.ElideRight
            visible: text !== ""
            horizontalAlignment: card.round ? Text.AlignHCenter : Text.AlignLeft
        }
    }
    ZmTip { text: card.tip; shown: ma.containsMouse && card.tip !== "" && card.tip !== card.title; below: false }
}
