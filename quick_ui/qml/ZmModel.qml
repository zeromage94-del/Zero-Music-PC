// A list taken from a bridge's state that only changes when that entry really changes, so
// views using it are not rebuilt (and do not jump back to the top) when other widgets update.
// `aboutToChange` lets a view remember its scroll position across the update.
import QtQuick

QtObject {
    id: m
    property QtObject bridge
    property string key: ""
    property string field: ""          // optional: a field of the entry (e.g. "rows", "items")
    property var value: []
    signal aboutToChange()
    function read() {
        var v = bridge ? bridge.get(key) : undefined
        if (v !== undefined && v !== null && field !== "") v = v[field]
        return (v === undefined || v === null) ? [] : v
    }
    function reload() { aboutToChange(); value = read() }
    Component.onCompleted: value = read()
    onKeyChanged: reload()
    onBridgeChanged: reload()
    property Connections _c: Connections {
        target: m.bridge
        function onKeysChanged(keys) { if (keys.indexOf(m.key) >= 0) m.reload() }
    }
}
