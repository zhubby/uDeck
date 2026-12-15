// SPDX-License-Identifier: GPL-2.0-or-later
/*
[INPUT]: 读取共享卡片模型、来源焦点和滚动位置。
[OUTPUT]: 按三行布局展示图片，向控制器提交可见范围。
[POS]: Photo 图库视图，缩略图由后台按需生成。
[PROTOCOL]: Update this header on change, then check AGENTS.md
*/
import QtQuick
import "../../common/qml" as Common

Item {
    id: root
    required property var host
    required property var colors
    readonly property int tab: host.state.tab
    onTabChanged: Qt.callLater(grid.restore)
    onVisibleChanged: if (visible) Qt.callLater(grid.restore)

    GridView {
        id: grid
        objectName: "photoGrid"
        anchors.fill: parent
        anchors.leftMargin: 22; anchors.rightMargin: 22
        anchors.topMargin: 12; anchors.bottomMargin: 12
        readonly property int columns: root.host.width < 1100 ? 4 : 5
        cellWidth: Math.floor(width / columns)
        cellHeight: height / 3
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        highlightFollowsCurrentItem: false
        model: controller.cardModel
        currentIndex: controller.selectedIndex
        function reportRange() {
            if (!visible || !count || cellHeight <= 0 || cellWidth <= 0) return
            const y = Math.max(0, contentY - originY)
            const first = Math.floor(y / cellHeight) * columns
            const last = Math.ceil((y + height) / cellHeight - 0.0001) * columns - 1
            controller.gridRange(first, Math.min(count - 1, last), cellWidth, Math.ceil(cellHeight), y)
        }
        function reveal() {
            if (!visible || currentIndex < 0 || currentIndex >= count) return
            positionViewAtIndex(currentIndex, GridView.Contain)
            reportRange()
        }
        function restore() {
            if (!visible || !count) return
            contentY = originY + Math.min(root.host.state.photoScrollY, Math.max(0, contentHeight - height))
            reveal()
        }
        onContentYChanged: Qt.callLater(reportRange)
        onCurrentIndexChanged: Qt.callLater(reveal)
        onCountChanged: Qt.callLater(restore)
        onCellWidthChanged: Qt.callLater(reportRange)
        onCellHeightChanged: Qt.callLater(reportRange)
        onColumnsChanged: controller.setColumns(columns)
        Component.onCompleted: {
            controller.setColumns(columns)
            Qt.callLater(restore)
        }
        Connections {
            target: controller
            function onSelectionChanged() { Qt.callLater(grid.reveal) }
        }
        Connections {
            target: root.host
            function onActiveChanged() { if (root.host.active) Qt.callLater(grid.reportRange) }
        }
        delegate: Item {
            id: cell
            required property var entry
            required property int index
            width: grid.cellWidth; height: grid.cellHeight
            Rectangle {
                anchors.fill: parent; anchors.margins: 4
                color: root.colors.panel
                radius: 5
                Image {
                    anchors.fill: parent; anchors.margins: 5
                    source: cell.entry.cover || ""
                    fillMode: Image.PreserveAspectCrop
                    cache: false
                    clip: true
                }
                Text {
                    visible: !!cell.entry.photoError
                    width: parent.width - 24; anchors.centerIn: parent
                    text: cell.entry.title
                    textFormat: Text.PlainText; elide: Text.ElideMiddle
                    horizontalAlignment: Text.AlignHCenter
                    color: root.colors.muted
                    font.family: root.host.fontFamily; font.pixelSize: 18
                }
                border.width: cell.index === controller.selectedIndex ? 4 : 0
                border.color: root.colors.accent
                MouseArea {
                    anchors.fill: parent
                    onClicked: {
                        controller.select(cell.entry.id)
                        controller.dispatch("accept")
                    }
                }
            }
        }
    }
    Column {
        anchors.centerIn: parent
        visible: !grid.count
        spacing: 24
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: root.host.state.photoEmpty
            color: root.colors.text
            font.family: root.host.fontFamily; font.pixelSize: 26
        }
        Row {
            spacing: 16
            Common.SuiteButton {
                colors: root.colors; fontFamily: root.host.fontFamily
                text: root.host.tr(root.host.msg.ADD_FOLDER)
                selected: true
                onActivated: controller.dispatch("accept")
            }
            Common.SuiteButton {
                colors: root.colors; fontFamily: root.host.fontFamily
                text: root.host.tr(root.host.msg.REFRESH)
                onActivated: controller.command("refresh")
            }
        }
    }
}
