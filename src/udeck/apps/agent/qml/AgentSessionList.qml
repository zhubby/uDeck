/*
[INPUT]: 依赖控制器会话索引、当前会话身份、主题和共享焦点框。
[OUTPUT]: 提供会话列表、可由手柄选中的新建入口与会话操作。
[POS]: Agent 左栏；选择会话只切换本地历史，续聊由右栏发起。
[PROTOCOL]: Update this header on change, then check AGENTS.md
*/
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../../qml" as Shared

Rectangle {
    id: sidebar
    required property var host
    required property var colors
    readonly property var msg: controller.messageKeys
    readonly property var state: host.state
    readonly property bool focused: !!state.sessionListFocused
    readonly property string selected: focused ? state.sessionSelection : state.session
    color: colors.input
    radius: 11
    border.color: colors.divider

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 10
        spacing: 10

        Text {
            Layout.fillWidth: true
            Layout.leftMargin: 4
            text: host.tr(msg.AGENT_SESSIONS)
            color: colors.text
            font.family: host.fontFamily
            font.pixelSize: 19
            font.weight: Font.DemiBold
        }
        AgentButton {
            id: newSession
            objectName: "agentNewSession"
            Layout.fillWidth: true
            compact: true
            primary: sidebar.focused && !sidebar.state.sessionSelection
            text: host.tr(sidebar.state.hasInstalledAgent ? msg.AGENT_NEW : msg.AGENT_INSTALL_FIRST)
            glyph: sidebar.state.hasInstalledAgent ? "plus-lg" : "download"
            colors: sidebar.colors
            fontFamily: host.fontFamily
            enabled: !sidebar.state.busy
            onActivated: controller.newSession()
        }
        Shared.FocusFrame {
            parent: sidebar
            target: newSession
            active: sidebar.focused && !sidebar.state.sessionSelection && host.active && !sidebar.state.menu.title
            accent: colors.accent
            reducedMotion: controller.reducedMotion
        }
        ListView {
            id: sessions
            objectName: "agentSessionList"
            Layout.fillWidth: true
            Layout.fillHeight: true
            model: controller.sessionRows
            currentIndex: {
                const rows = controller.sessionRows
                return rows.findIndex(row => row.id === sidebar.selected)
            }
            clip: true
            spacing: 6
            keyNavigationEnabled: false
            boundsBehavior: Flickable.StopAtBounds
            highlightFollowsCurrentItem: false
            ScrollBar.vertical: ScrollBar { palette: sidebar.colors.controls }

            Shared.SelectionViewport {
                view: sessions
                active: sessions.visible && sidebar.focused && host.active && !sidebar.state.menu.title
                reducedMotion: controller.reducedMotion
            }
            Shared.FocusFrame {
                parent: sessions.contentItem
                target: sessions.currentItem
                active: sessions.visible && sidebar.focused && host.active && !sidebar.state.menu.title
                accent: colors.accent
                reducedMotion: controller.reducedMotion
            }

            delegate: Rectangle {
                id: row
                required property var modelData
                required property int index
                readonly property bool current: modelData.id === sidebar.state.session
                objectName: "agentSession-" + modelData.id
                width: sessions.width
                height: 94
                radius: 8
                color: current ? colors.selected : colors.panel
                border.color: current ? colors.border : colors.rowBorder
                opacity: sidebar.state.busy && !current ? 0.55 : 1

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 10
                    spacing: 4
                    Text {
                        Layout.fillWidth: true
                        text: row.modelData.title
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        font.family: host.fontFamily
                        font.pixelSize: 17
                        font.weight: Font.DemiBold
                        color: colors.text
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6
                        AgentIcon { name: row.modelData.agent; size: 14 }
                        Text {
                            Layout.fillWidth: true
                            text: row.modelData.agentName
                            textFormat: Text.PlainText
                            elide: Text.ElideRight
                            font.family: host.fontFamily
                            font.pixelSize: 13
                            color: colors.muted
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: row.modelData.directory
                        textFormat: Text.PlainText
                        elide: Text.ElideMiddle
                        font.family: host.fontFamily
                        font.pixelSize: 12
                        color: colors.muted
                    }
                }
                MouseArea {
                    anchors.fill: parent
                    enabled: !sidebar.state.busy && !sidebar.state.menu.title
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    onClicked: function(mouse) {
                        if (mouse.button === Qt.RightButton)
                            controller.sessionActions(row.modelData.id)
                        else
                            controller.selectSession(row.modelData.id)
                    }
                    onPressAndHold: controller.sessionActions(row.modelData.id)
                }
            }

            Text {
                anchors.centerIn: parent
                width: parent.width - 20
                visible: sessions.count === 0
                text: host.tr(msg.AGENT_EMPTY_HISTORY)
                wrapMode: Text.Wrap
                horizontalAlignment: Text.AlignHCenter
                color: colors.muted
                font.family: host.fontFamily
                font.pixelSize: 16
            }
        }
        AgentButton {
            Layout.fillWidth: true
            visible: !!sidebar.selected
            compact: true
            text: host.tr(msg.ACTIONS)
            glyph: "three-dots"
            colors: sidebar.colors
            fontFamily: host.fontFamily
            enabled: !sidebar.state.busy
            onActivated: controller.sessionActions(sidebar.selected)
        }
    }
}
