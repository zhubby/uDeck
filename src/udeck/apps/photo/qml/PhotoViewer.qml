// SPDX-License-Identifier: GPL-2.0-or-later
/*
[INPUT]: 依赖方向校正后的大图、倍率和限位偏移。
[OUTPUT]: 显示序号和倍率，转发拖动、滚轮和切图操作。
[POS]: 图库和 Files 临时浏览共用的大图视图。
[PROTOCOL]: Update this header on change, then check AGENTS.md
*/
import QtQuick

Rectangle {
    id: root
    objectName: "photoViewer"
    required property var host
    required property var view
    color: "#0d0e11"
    clip: true

    function resizeView() {
        if (visible && width > 0 && height > 0)
            controller.viewport(Math.round(width), Math.round(height))
    }
    onWidthChanged: Qt.callLater(resizeView)
    onHeightChanged: Qt.callLater(resizeView)
    onVisibleChanged: Qt.callLater(resizeView)
    Component.onCompleted: Qt.callLater(resizeView)

    Image {
        objectName: "photoFrame"
        anchors.centerIn: parent
        anchors.horizontalCenterOffset: root.view.x
        anchors.verticalCenterOffset: root.view.y
        width: parent.width * root.view.zoom
        height: parent.height * root.view.zoom
        source: root.visible ? root.view.url : ""
        fillMode: Image.PreserveAspectFit
        cache: false
    }
    Text {
        anchors.centerIn: parent
        text: root.view.error || ""
        font.family: root.host.fontFamily; font.pixelSize: 24
        color: "white"
    }
    MouseArea {
        id: panArea
        anchors.fill: parent
        enabled: root.visible && root.host.active && !root.host.state.menu.title
        property point last
        property bool dragging: false
        onPressed: function(mouse) {
            last = Qt.point(mouse.x, mouse.y)
            dragging = true
        }
        onPositionChanged: function(mouse) {
            if (!dragging || !pressed) return
            controller.pan(mouse.x - last.x, mouse.y - last.y)
            last = Qt.point(mouse.x, mouse.y)
        }
        onReleased: dragging = false
        onCanceled: dragging = false
        onEnabledChanged: dragging = false
        onWheel: function(wheel) {
            if (wheel.angleDelta.y)
                controller.dispatch(wheel.angleDelta.y > 0 ? "accept" : "context")
        }
    }
    component Badge: Rectangle {
        property alias label: caption.text
        height: 38; width: caption.implicitWidth + 28
        anchors.top: parent.top; anchors.topMargin: 18
        color: "#b0000000"; radius: 8
        Text {
            id: caption
            anchors.centerIn: parent
            color: "white"; font.family: root.host.fontFamily; font.pixelSize: 20
        }
    }
    Badge {
        anchors.left: parent.left; anchors.leftMargin: 20
        label: root.view.total ? root.view.number + " / " + root.view.total : String(root.view.number)
    }
    Badge {
        anchors.right: parent.right; anchors.rightMargin: 20
        visible: root.view.zoom > 1
        label: root.view.zoom + "×"
    }
    component Arrow: Rectangle {
        required property bool previous
        objectName: previous ? "photoPrev" : "photoNext"
        anchors.verticalCenter: parent.verticalCenter
        width: 52; height: 64; radius: 12
        color: "#a0000000"
        enabled: previous ? root.view.canPrev : root.view.canNext
        opacity: enabled ? 1 : 0.25
        Accessible.role: Accessible.Button
        Accessible.name: root.host.tr(previous ? root.host.msg.PHOTO_PREV : root.host.msg.PHOTO_NEXT)
        Accessible.onPressAction: if (enabled) activate()
        function activate() { controller.dispatch(previous ? "previous-tab" : "next-tab") }
        Text {
            anchors.centerIn: parent
            anchors.verticalCenterOffset: -3
            text: parent.previous ? "‹" : "›"
            color: "white"; font.pixelSize: 44
        }
        MouseArea { anchors.fill: parent; onClicked: parent.activate() }
    }
    Arrow { previous: true; anchors.left: parent.left; anchors.leftMargin: 20 }
    Arrow { previous: false; anchors.right: parent.right; anchors.rightMargin: 20 }
}
