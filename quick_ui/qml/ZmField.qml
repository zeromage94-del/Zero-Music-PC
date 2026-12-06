// One-line (or multi-line) text field. Emits edited(text) as the user types and submitted().
import QtQuick

Rectangle {
    id: fld
    property string text: ""
    property string placeholder: ""
    property bool multiline: false
    property bool password: false
    property string icon: ""
    signal edited(string text)
    signal submitted()
    implicitHeight: multiline ? 96 : 34
    implicitWidth: 220
    radius: multiline ? 12 : 17
    color: input.activeFocus || edit.activeFocus ? Qt.rgba(1, 1, 1, 0.10) : Qt.rgba(1, 1, 1, 0.06)
    border.color: input.activeFocus || edit.activeFocus ? Qt.rgba(0.83, 0.69, 0.22, 0.65) : Qt.rgba(1, 1, 1, 0.11)
    opacity: enabled ? 1 : 0.5
    onTextChanged: {
        if (!multiline && input.text !== text) input.text = text
        if (multiline && edit.text !== text) edit.text = text
    }
    Image {
        id: ic
        visible: fld.icon !== ""
        anchors.left: parent.left; anchors.leftMargin: 12
        anchors.verticalCenter: parent.verticalCenter
        width: 15; height: 15; sourceSize: Qt.size(30, 30)
        source: fld.icon !== "" ? "image://zm/icon/" + fld.icon + "/8a877f" : ""
    }
    TextInput {
        id: input
        visible: !fld.multiline
        anchors.left: ic.visible ? ic.right : parent.left
        anchors.leftMargin: ic.visible ? 8 : 14
        anchors.right: parent.right; anchors.rightMargin: 14
        anchors.verticalCenter: parent.verticalCenter
        color: "#F2F0E8"; font.pixelSize: 13; clip: true; selectByMouse: true
        selectionColor: Qt.rgba(0.83, 0.69, 0.22, 0.45)
        echoMode: fld.password ? TextInput.Password : TextInput.Normal
        onTextEdited: fld.edited(text)
        Keys.onReturnPressed: fld.submitted()
        Keys.onEnterPressed: fld.submitted()
        Text { anchors.fill: parent; verticalAlignment: Text.AlignVCenter; visible: input.text === ""
               text: fld.placeholder; color: "#77746c"; font.pixelSize: 13; elide: Text.ElideRight }
    }
    Flickable {
        id: flk
        visible: fld.multiline
        anchors.fill: parent
        anchors.margins: 10
        contentHeight: edit.implicitHeight
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        TextEdit {
            id: edit
            width: flk.width
            color: "#F2F0E8"; font.pixelSize: 12; selectByMouse: true; wrapMode: TextEdit.Wrap
            selectionColor: Qt.rgba(0.83, 0.69, 0.22, 0.45)
            onTextChanged: if (activeFocus) fld.edited(text)
            onCursorRectangleChanged: {
                if (cursorRectangle.y < flk.contentY) flk.contentY = cursorRectangle.y
                else if (cursorRectangle.y + cursorRectangle.height > flk.contentY + flk.height)
                    flk.contentY = cursorRectangle.y + cursorRectangle.height - flk.height
            }
            Text { width: parent.width; visible: edit.text === ""; text: fld.placeholder
                   color: "#77746c"; font.pixelSize: 12; wrapMode: Text.WordWrap }
        }
    }
}
