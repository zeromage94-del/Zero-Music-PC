// Zero Music: generic Qt Quick page over a classic form (Downloads, Histórico, Configurações).
// The structure comes from the classic page itself (quick_ui/form.py), so every option is there.
import QtQuick
import QtQuick.Layouts

Item {
    id: root
    Flickable {
        id: flick
        anchors.fill: parent
        anchors.rightMargin: 12
        contentWidth: width
        contentHeight: Math.max(height, body.implicitHeight + 24)
        boundsBehavior: Flickable.StopAtBounds
        flickDeceleration: 4000
        maximumFlickVelocity: 3500
        clip: true
        ZmNode {
            id: body
            x: 4
            y: 4
            width: flick.width - 8
            height: Math.max(implicitHeight, flick.height - 8)
            node: page.tree
        }
    }
    ZmScrollBar { flick: flick; anchors.right: parent.right; anchors.top: parent.top }
}
