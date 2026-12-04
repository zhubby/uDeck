/*
[INPUT]: 依赖共享窗口、主题、Agent 控制器与 ACP 消息模型。
[OUTPUT]: 提供大字号分栏聊天、离线草稿提交、手柄阅读和按键提示。
[POS]: Agent 的内容视图。
[PROTOCOL]: Update this header on change, then check AGENTS.md
*/
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: surface
    required property var host
    required property var colors
    readonly property var msg: controller.messageKeys
    readonly property bool editing: composer.activeFocus
    readonly property var state: host.state
    readonly property bool inSettings: state.page === "agent-settings"
    readonly property var attachments: state.attachments || []
    readonly property bool onboarding: !state.session && !state.workspace
    readonly property string startLabel: host.tr(state.hasInstalledAgent ? msg.AGENT_NEW : msg.AGENT_INSTALL_FIRST)
    readonly property string startIcon: state.hasInstalledAgent ? "plus-lg" : "download"
    readonly property int gutter: width <= 1000 ? 24 : 32
    readonly property bool promptReady: state.canCompose && !composer.inputMethodComposing
        && (composer.text.trim().length > 0 || attachments.length > 0)
    readonly property var footerHints: inSettings ? [
        [["gamecube_button_color_a"], msg.ACTIONS, "accept"],
        [["gamecube_button_color_b"], msg.BACK, "back"]
    ] : state.sessionListFocused ? [
        [["gamecube_button_color_a"], state.sessionSelection ? msg.OPEN : msg.AGENT_NEW, "accept", !state.busy],
        [["gamecube_button_color_b"], msg.BACK, "back"],
        [["gamecube_button_y"], msg.ACTIONS, "quick-settings", !state.busy],
        [["gamecube_dpad"], msg.AGENT_SESSIONS]
    ] : editing ? [
        [["gamecube_button_color_a"], msg.AGENT_SEND, "accept", promptReady],
        [["gamecube_button_color_b"], msg.AGENT_LEAVE_PROMPT, "back"],
        [["gamecube_button_x"], msg.AGENT_SESSIONS, "context", !state.busy],
        [["gamecube_button_y"], msg.ACTIONS, "quick-settings"]
    ] : [
        [["gamecube_button_color_a"], transcript.canExpand ? transcript.readItem.actionLabel
            : state.connectionState === "auth" ? msg.AGENT_LOGIN : state.session ? msg.AGENT_EDIT_PROMPT
            : state.hasInstalledAgent ? msg.AGENT_NEW : msg.AGENT_INSTALL_FIRST, "accept",
            transcript.canExpand || state.canCompose || (!state.busy && !state.session)
                || state.connectionState === "auth"],
        [["gamecube_button_color_b"], msg.BACK, "back"],
        [["gamecube_button_x"], msg.AGENT_SESSIONS, "context", !state.busy],
        [["gamecube_button_y"], state.turn ? msg.AGENT_STOP : msg.ACTIONS, "quick-settings",
            state.connectionState !== "stopping"]
    ].concat(transcript.count ? [
        [["gamecube_dpad"], msg.AGENT_READ_MESSAGES],
        [["gamecube_trigger_l", "/", "gamecube_trigger_r"], msg.PAGES]
    ] : [])
    property string draftSession: ""
    property var drafts: ({})

    onStateChanged: syncDraft()
    Component.onCompleted: syncDraft()

    function syncDraft() {
        if (!composer || draftSession === (state.session || ""))
            return
        if (draftSession)
            drafts[draftSession] = composer.text
        draftSession = state.session || ""
        composer.text = drafts[draftSession] || ""
        transcript.latest()
    }

    function send() {
        if (promptReady)
            controller.sendPrompt(composer.text)
    }

    function insertPrompt(text) {
        if (!state.canSend || state.menu.title)
            return
        composer.text = text
        composer.forceActiveFocus()
        composer.cursorPosition = composer.text.length
    }

    Connections {
        target: controller
        function onEditPrompt() {
            if (surface.state.canCompose && !surface.state.menu.title)
                composer.forceActiveFocus()
        }
        function onSubmitPrompt() { surface.send() }
        function onPromptSubmitted(text) {
            if (composer.text === text)
                composer.text = ""
            composer.focus = false
            host.focusInput()
            transcript.latest()
        }
        function onLeavePrompt() { composer.focus = false; host.focusInput() }
        function onInsertPrompt(text) { surface.insertPrompt(text) }
        function onAcceptTranscript() {
            if (transcript.canExpand)
                transcript.readItem.activate()
            else
                controller.primarySessionAction()
        }
        function onScrollTranscript(delta) { transcript.read(delta) }
        function onPageTranscript(delta) { transcript.page(delta) }
        function onBackTranscript() {
            if (!transcript.follow || transcript.readIndex >= 0)
                transcript.latest()
            else
                controller.command("home")
        }
    }

    RowLayout {
        anchors.fill: parent
        anchors.margins: surface.gutter
        anchors.topMargin: 10
        anchors.bottomMargin: 8
        spacing: 16
        visible: !surface.inSettings

        AgentSessionList {
            Layout.preferredWidth: Math.min(300, Math.round(surface.width * 0.25))
            Layout.fillHeight: true
            host: surface.host
            colors: surface.colors
        }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumWidth: 0
            spacing: 8

            RowLayout {
                Layout.fillWidth: true
                spacing: 12

                Rectangle {
                    visible: !surface.onboarding
                    Layout.preferredWidth: 38
                    Layout.preferredHeight: 38
                    radius: 9
                    color: colors.panel
                    border.color: colors.divider
                    AgentIcon {
                        anchors.centerIn: parent
                        name: surface.state.agentId || "chat-square-text"
                        size: 19
                    }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    visible: !surface.onboarding
                    spacing: 2
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 10
                        Text {
                            text: surface.state.agentName || ""
                            font.family: host.fontFamily
                            font.pixelSize: 25
                            font.weight: Font.DemiBold
                            color: colors.text
                            textFormat: Text.PlainText
                        }
                        Rectangle {
                            Layout.preferredWidth: connection.implicitWidth + 16
                            Layout.preferredHeight: 27
                            radius: 5
                            color: surface.state.turn ? colors.selected : colors.panel
                            Row {
                                id: connection
                                anchors.centerIn: parent
                                spacing: 6
                                Rectangle {
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: 5
                                    height: 5
                                    radius: width / 2
                                    color: connectionLabel.color
                                }
                                Text {
                                    id: connectionLabel
                                    text: surface.state.connection || ""
                                    font.family: host.fontFamily
                                    font.pixelSize: 17
                                    color: surface.state.connectionState === "ready" ? "#a7cea4"
                                        : surface.state.connectionState === "idle" ? colors.muted : colors.accent
                                }
                            }
                        }
                        Item { Layout.fillWidth: true }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        visible: !!surface.state.workspace
                        spacing: 8
                        AgentIcon { name: "folder2"; size: 15 }
                        Text {
                            Layout.fillWidth: true
                            text: surface.state.workspace || ""
                            font.family: host.fontFamily
                            font.pixelSize: 16
                            color: colors.muted
                            textFormat: Text.PlainText
                            elide: Text.ElideMiddle
                        }
                    }
                }
                Item { Layout.fillWidth: true; visible: surface.onboarding }

            }

            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                color: "transparent"

                AgentTranscript {
                    id: transcript
                    anchors.fill: parent
                    anchors.margins: 8
                    surface: surface
                    host: surface.host
                    colors: surface.colors
                }
                AgentButton {
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    anchors.rightMargin: 16
                    anchors.bottomMargin: 6
                    visible: !transcript.follow && !transcript.atYEnd
                    compact: true
                    text: host.tr(msg.AGENT_LATEST)
                    glyph: "chevron-right"
                    colors: surface.colors
                    fontFamily: host.fontFamily
                    onActivated: transcript.latest()
                }

                ColumnLayout {
                    anchors.centerIn: parent
                    width: Math.min(parent.width - 36, 520)
                    spacing: 14
                    visible: transcript.count === 0 && !controller.messages.waiting

                    Rectangle {
                        Layout.alignment: Qt.AlignHCenter
                        Layout.preferredWidth: 64
                        Layout.preferredHeight: 64
                        radius: 15
                        color: colors.selected
                        AgentIcon {
                            anchors.centerIn: parent
                            name: "chat-square-text"
                            size: 31
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: host.tr(msg.AGENT_START_TITLE)
                        font.family: host.fontFamily
                        font.pixelSize: 29
                        color: colors.text
                        horizontalAlignment: Text.AlignHCenter
                    }
                    Text {
                        Layout.fillWidth: true
                        text: host.tr(msg.AGENT_START_BODY)
                        wrapMode: Text.Wrap
                        horizontalAlignment: Text.AlignHCenter
                        color: colors.muted
                        font.family: host.fontFamily
                        font.pixelSize: 22
                    }
                    AgentButton {
                        Layout.alignment: Qt.AlignHCenter
                        Layout.topMargin: 3
                        visible: surface.onboarding
                        enabled: !surface.state.busy
                        text: surface.startLabel
                        glyph: surface.startIcon
                        primary: true
                        colors: surface.colors
                        fontFamily: host.fontFamily
                        onActivated: controller.newSession()
                    }
                }
            }

            RowLayout {
                visible: surface.attachments.length > 0
                Layout.fillWidth: true
                spacing: 8

                AgentIcon { name: "folder2"; size: 15 }

                Text {
                    Layout.fillWidth: true
                    text: surface.attachments.join("  ·  ")
                    font.family: host.fontFamily
                    font.pixelSize: 19
                    color: colors.muted
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                }
                AgentButton {
                    visible: surface.state.canSend
                    compact: true
                    text: host.tr(msg.REMOVE)
                    colors: surface.colors
                    fontFamily: host.fontFamily
                    onActivated: controller.runSessionAction("choices", {
                        title: host.tr(msg.REMOVE),
                        actions: surface.attachments.map((name, index) => ({
                            text: name, action: "remove_attachment", arguments: {index: index}
                        }))
                    })
                }
            }

            Rectangle {
                id: composerBar
                objectName: "agentComposerBar"
                visible: surface.state.session !== ""
                Layout.fillWidth: true
                Layout.preferredHeight: 62
                radius: 14
                color: composer.activeFocus ? colors.header : colors.panel
                border.color: composer.activeFocus ? colors.accent : colors.border

                TextField {
                    id: composer
                    objectName: "agentPrompt"
                    property var inputController: controller
                    onActiveFocusChanged: if (activeFocus) controller.focusConversation()
                    anchors.left: parent.left
                    anchors.right: composerAction.left
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    anchors.margins: 1
                    anchors.rightMargin: 8
                    enabled: surface.state.canCompose
                    placeholderText: host.tr(surface.editing ? msg.AGENT_PROMPT : msg.AGENT_EDIT_PROMPT)
                    selectByMouse: true
                    color: colors.text
                    palette: surface.colors.controls
                    font.family: host.fontFamily
                    font.pixelSize: 24
                    leftPadding: 12
                    rightPadding: 0
                    verticalAlignment: TextInput.AlignVCenter
                    background: null
                    Keys.onPressed: function(event) {
                        if (inputMethodComposing)
                            return
                        if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                            if (!event.isAutoRepeat)
                                surface.send()
                            event.accepted = true
                        } else if (event.key === Qt.Key_Escape) {
                            composer.focus = false
                            host.focusInput()
                            event.accepted = true
                        }
                    }
                }
                AgentButton {
                    id: composerAction
                    objectName: "agentComposerAction"
                    anchors.right: composerBar.right
                    anchors.rightMargin: 4
                    anchors.verticalCenter: composerBar.verticalCenter
                    compact: true
                    enabled: surface.state.connectionState === "sending" || surface.promptReady
                    text: host.tr(surface.state.turn ? msg.AGENT_STOP : msg.AGENT_SEND)
                    glyph: surface.state.turn ? "stop-fill" : "send"
                    primary: surface.promptReady
                    destructive: surface.state.turn
                    colors: surface.colors
                    fontFamily: host.fontFamily
                    onActivated: {
                        if (surface.state.turn)
                            controller.stopTurn()
                        else
                            surface.send()
                    }
                }
            }

        }
    }

    AgentManage {
        anchors.fill: parent
        anchors.margins: surface.gutter
        anchors.topMargin: 18
        host: surface.host
        colors: surface.colors
        visible: surface.inSettings
    }
}
