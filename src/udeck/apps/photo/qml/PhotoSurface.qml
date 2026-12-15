// SPDX-License-Identifier: GPL-2.0-or-later
/*
[INPUT]: 依赖共享窗口、主题、照片控制器和视口状态。
[OUTPUT]: 提供图库、大图与可点击的页脚提示。
[POS]: 独立应用外壳加载的 Photo 内容区。
[PROTOCOL]: Update this header on change, then check AGENTS.md
*/
import QtQuick

Item {
    id: root
    required property var host
    required property var colors
    readonly property var msg: host.msg
    readonly property var view: controller.photoView
    readonly property bool multiple: host.state.tabs.length > 1
    readonly property var footerHints: host.photoViewer ? [
        [["gamecube_button_color_a"], msg.PHOTO_ZOOM_IN, "accept", view.canZoomIn],
        [["gamecube_button_x"], msg.PHOTO_ZOOM_OUT, "context", view.canZoomOut],
        [["gamecube_button_color_b"], msg.BACK, "back"],
        [["gamecube_trigger_l"], msg.PHOTO_PREV, "previous-tab", view.canPrev],
        [["gamecube_trigger_r"], msg.PHOTO_NEXT, "next-tab", view.canNext]
    ] : [
        [["gamecube_button_color_a"], host.state.count ? msg.OPEN : msg.ADD_FOLDER, "accept"],
        [["gamecube_button_color_b"], msg.BACK, "back"],
        [["gamecube_button_y"], msg.PHOTO_SOURCES, "quick-settings"],
        [["gamecube_trigger_l"], msg.PHOTO_PREV_TAB, "previous-tab", multiple],
        [["gamecube_trigger_r"], msg.PHOTO_NEXT_TAB, "next-tab", multiple]
    ]

    PhotoGrid {
        anchors.fill: parent
        visible: !root.host.photoViewer
        host: root.host; colors: root.colors
    }
    PhotoViewer {
        anchors.fill: parent
        visible: root.host.photoViewer
        host: root.host; view: root.view
    }
}
