/*
[INPUT]: 依赖会话消息模型、分栏视图、主题和回复组件。
[OUTPUT]: 提供大字号正式聊天、动态临时活动和待确认操作。
[POS]: Agent 右栏消息区；会话列表和输入框由 AgentSurface 编排。
[PROTOCOL]: Update this header on change, then check AGENTS.md
*/
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../../qml" as Shared

ListView {
    id: transcript
    required property var surface
    required property var host
    required property var colors
    readonly property var msg: controller.messageKeys
    objectName: "agentTranscript"
    clip: true
    spacing: 12
    model: controller.messages
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ScrollBar {
        palette: surface.colors.controls
        onPressedChanged: {
            if (pressed) {
                transcript.readIndex = -1
                transcript.follow = false
            } else {
                transcript.follow = transcript.atYEnd
            }
        }
    }
    property bool follow: true
    property int readIndex: -1
    property Item readItem: null
    readonly property bool canExpand: !surface.editing && readItem !== null && !!readItem.actionLabel

    function latest() {
        readIndex = -1
        follow = true
        positionViewAtEnd()
    }

    function toggleDetails(item) {
        follow = false
        readIndex = item.index
        item.expanded = !item.expanded
        Qt.callLater(revealSelection)
    }

    function revealSelection() {
        if (readItem && readItem.height <= height)
            positionViewAtIndex(readIndex, ListView.Contain)
    }

    function read(delta) {
        if (!delta) {
            latest()
            return
        }
        if (!count)
            return
        forceLayout()
        if (follow)
            positionViewAtEnd()
        const visibleIndex = atYEnd ? count - 1 : Math.max(0, indexAt(1, contentY + spacing + 1))
        const from = readIndex < 0 ? visibleIndex : readIndex
        const item = itemAtIndex(from)
        if (item && item.height > height) {
            const lower = Math.max(originY, item.y)
            const upper = Math.max(lower, item.y + item.height - height)
            if ((delta < 0 && contentY > lower + 1) || (delta > 0 && contentY < upper - 1)) {
                follow = false
                readIndex = from
                contentY = Math.max(lower, Math.min(upper, contentY + delta * height * 0.65))
                return
            }
        }
        if (delta > 0 && from >= count - 1) {
            if (readIndex < 0 && item && item.actionLabel) {
                follow = false
                readIndex = from
            } else {
                latest()
            }
            return
        }
        follow = false
        readIndex = Math.max(0, Math.min(count - 1, from + delta))
        positionViewAtIndex(readIndex, ListView.Contain)
    }

    function page(delta) {
        if (!count)
            return
        forceLayout()
        if (follow)
            positionViewAtEnd()
        const lower = originY
        const upper = Math.max(lower, originY + contentHeight - height)
        follow = false
        readIndex = -1
        contentY = Math.max(lower, Math.min(upper, contentY + delta * height * 0.85))
        if (delta > 0 && contentY >= upper - 1)
            latest()
    }

    Shared.FocusFrame {
        parent: transcript.contentItem
        target: transcript.readItem
        active: transcript.visible && host.active && !surface.editing && !surface.state.sessionListFocused && !surface.state.menu.title
        accent: colors.accent
        reducedMotion: controller.reducedMotion
    }

    onMovementStarted: { readIndex = -1; follow = false }
    onMovementEnded: follow = atYEnd
    onContentHeightChanged: if (follow) Qt.callLater(restoreEnd)
    onHeightChanged: if (follow) Qt.callLater(restoreEnd)
    function restoreEnd() {
        if (follow && !moving)
            positionViewAtEnd()
    }

    Connections {
        target: controller.messages
        function onModelReset() {
            transcript.latest()
            Qt.callLater(transcript.restoreEnd)
        }
        function onRowsInserted() { if (transcript.follow) Qt.callLater(transcript.restoreEnd) }
        function onRowsRemoved(parent, first, last) {
            if (transcript.readIndex > last)
                transcript.readIndex -= last - first + 1
            else if (transcript.readIndex >= first)
                transcript.readIndex = -1
        }
    }

    footer: Item {
        objectName: "agentThinkingPlaceholder"
        width: transcript.width
        height: controller.messages.waiting ? activity.implicitHeight + 24 : 0
        visible: controller.messages.waiting
        RowLayout {
            id: activity
            x: 8
            width: parent.width - 24
            anchors.verticalCenter: parent.verticalCenter
            spacing: 12
            AgentIcon {
                Layout.alignment: Qt.AlignTop
                Layout.topMargin: 3
                name: ["tool", "terminal"].includes(controller.messages.activityKind)
                    ? "terminal" : surface.state.agentId || "chat-square-text"
                size: 24
            }
            Row {
                Layout.alignment: Qt.AlignVCenter
                spacing: 5
                Repeater {
                    model: 3
                    Rectangle {
                        required property int index
                        width: 5; height: 5; radius: 2.5
                        color: colors.accent
                        opacity: 0.55
                        SequentialAnimation on opacity {
                            running: transcript.visible && host.active && controller.messages.waiting
                                && !controller.reducedMotion
                            loops: Animation.Infinite
                            PauseAnimation { duration: index * 130 }
                            NumberAnimation { to: 1; duration: 260 }
                            NumberAnimation { to: 0.35; duration: 400 }
                            PauseAnimation { duration: (2 - index) * 130 }
                        }
                    }
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 4
                Text {
                    Layout.fillWidth: true
                    text: {
                        const tool = ["tool", "terminal"].includes(controller.messages.activityKind)
                        const status = ({pending: msg.AGENT_TOOL_PENDING, in_progress: msg.RUNNING,
                            running: msg.RUNNING, completed: msg.DONE, failed: msg.AGENT_TOOL_FAILED,
                            cancelled: msg.AGENT_CANCELLED})[controller.messages.activityStatus]
                        return host.tr(tool ? msg.AGENT_TOOL : msg.AGENT_THOUGHT)
                            + (tool && status ? "  ·  " + host.tr(status) : "")
                    }
                    font.family: host.fontFamily
                    font.pixelSize: 22
                    color: colors.accent
                }
                Text {
                    objectName: "agentActivityText"
                    Layout.fillWidth: true
                    visible: !!text
                    text: controller.messages.activityText
                    textFormat: Text.PlainText
                    font.family: host.fontFamily
                    font.pixelSize: 21
                    wrapMode: Text.Wrap
                    maximumLineCount: 2
                    elide: Text.ElideRight
                    color: colors.muted
                }
            }
        }
        onHeightChanged: if (transcript.follow) Qt.callLater(transcript.restoreEnd)
    }

    delegate: Item {
        id: entry
        required property string entryKind
        required property string entryText
        required property string entryStatus
        required property string entryDetail
        required property var entryBlocks
        required property bool entryStreaming
        required property string entryOrigin
        required property int index
        objectName: "agentReplyRow-" + entryKind
        readonly property var blocks: entryBlocks || []
        readonly property var actions: (blocks || []).filter(block => entry.isActionEnabled(block))
        readonly property int actionCount: actions ? actions.length : 0
        readonly property bool streaming: entryStreaming
        readonly property bool reading: index === transcript.readIndex
        readonly property bool fromUser: entryKind === "user"
        readonly property bool fromAgent: entryKind === "agent"
        readonly property bool thought: entryKind === "thought"
        readonly property bool notice: entryKind === "notice"
        readonly property bool messageRow: fromUser || fromAgent
        readonly property bool awaitingUser: entryStatus === "pending"
            && ["request", "permission", "elicitation"].includes(entryKind)
        readonly property bool inlineDecision: awaitingUser && actionCount === 2 && blocks.length === 2
        readonly property bool failed: ["failed", "error", "refusal"].includes(entryStatus)
        readonly property color statusColor: failed ? colors.error
            : entryStatus === "completed" || entryStatus === "end_turn" ? "#a7cea4"
            : streaming || awaitingUser || ["in_progress", "running", "warning"].includes(entryStatus)
                ? colors.accent : colors.muted
        readonly property bool collapsible: thought || entryKind === "tool" || entryKind === "compaction"
            || entryKind === "subagent" || entryKind === "commands" || entryKind === "config"
            || entryKind === "remote_sessions" || entryKind === "terminal" || notice
            || entryKind === "session_info" || entryKind === "usage"
        readonly property bool hasDetails: collapsible &&
            (!!entryDetail || blocks.length > 0 || (thought && !!entryText))
        readonly property bool collapsed: hasDetails && !expanded
        readonly property bool completedTurn: entryKind === "result" && entryStatus === "end_turn"
            && !entryDetail && blocks.length === 0
        readonly property bool compactRow: collapsed || completedTurn
        readonly property bool summarized: !!entryText && (completedTurn || (collapsed && !thought))
        readonly property int verticalPadding: compactRow ? 2 : messageRow ? 12 : 8
        property Item audioItem: null
        readonly property string actionLabel: hasDetails && !expanded ? msg.AGENT_DETAILS
            : actionCount ? msg.ACTIONS
            : audioItem ? audioItem.audioActionLabel : hasDetails ? msg.AGENT_HIDE_DETAILS : ""
        readonly property string sender: ({
            user: host.tr(msg.AGENT_ME),
            agent: surface.state.agentName,
            thought: host.tr(msg.AGENT_THOUGHT),
            tool: host.tr(msg.AGENT_TOOL),
            plan: host.tr(msg.AGENT_PLAN),
            attachment: host.tr(msg.AGENT_ATTACHMENT),
            notice: host.tr(msg.AGENT_UPDATE),
            compaction: host.tr(msg.AGENT_COMPACTION),
            subagent: host.tr(msg.AGENT_SUBAGENT),
            commands: host.tr(msg.AGENT_PROTOCOL_COMMANDS),
            mode: host.tr(msg.AGENT_PROTOCOL_MODE),
            config: host.tr(msg.AGENT_PROTOCOL_CONFIG),
            session_info: host.tr(msg.AGENT_PROTOCOL_SESSION),
            usage: host.tr(msg.AGENT_PROTOCOL_USAGE),
            result: host.tr(msg.AGENT_PROTOCOL_RESULT),
            request: host.tr(msg.AGENT_PROTOCOL_REQUEST),
            permission: host.tr(msg.AGENT_PERMISSION),
            auth: host.tr(msg.AGENT_PROTOCOL_AUTH),
            remote_sessions: host.tr(msg.AGENT_PROTOCOL_REMOTE_SESSIONS),
            terminal: host.tr(msg.AGENT_PROTOCOL_TERMINAL),
            elicitation: host.tr(msg.AGENT_PROTOCOL_ELICITATION),
            child: host.tr(msg.AGENT_PROTOCOL_CHILD),
            info: host.tr(msg.AGENT_UPDATE)
        })[entryKind] || ""
        readonly property string heading: summarized
            ? (notice || completedTurn ? entryText : sender + "  ·  " + entryText)
            : sender
        readonly property string toolStatus: ({
            pending: host.tr(msg.AGENT_TOOL_PENDING),
            in_progress: host.tr(msg.RUNNING),
            completed: host.tr(msg.DONE),
            failed: host.tr(msg.AGENT_TOOL_FAILED),
            cancelled: host.tr(msg.AGENT_CANCELLED),
            running: host.tr(msg.RUNNING),
            idle: host.tr(msg.AGENT_IDLE)
        })[entryStatus] || entryStatus

        width: transcript.width - 12
        implicitHeight: bubbleRow.implicitHeight
        property bool expanded: false

        Text {
            id: naturalText
            visible: false
            text: entry.entryText
            textFormat: Text.PlainText
            font.family: host.fontFamily
            font.pixelSize: 24
        }

        function refreshAudio() {
            for (let i = 0; i < replyBlocks.count; i++) {
                const block = replyBlocks.itemAt(i)
                if (block && block.hasAudio) {
                    audioItem = block
                    return
                }
            }
            audioItem = null
        }

        function activate() {
            if (hasDetails && !expanded)
                transcript.toggleDetails(entry)
            else if (actionCount === 1)
                invokeAction(actions[0])
            else if (actionCount > 1)
                controller.runSessionAction("choices", {actions: actions, title: sender})
            else if (audioItem)
                audioItem.toggleAudio()
            else if (hasDetails)
                transcript.toggleDetails(entry)
        }

        function invokeAction(block) {
            if (isActionEnabled(block))
                controller.runSessionAction(block.action, block.arguments || {})
        }

        function isActionEnabled(block) {
            if (block.type !== "action" || !block.action || block.disabled)
                return false
            const connection = surface.state.connectionState
            if (["mode", "config", "command"].indexOf(block.action) >= 0)
                return surface.state.canSend
            return connection !== "idle"
        }
        onReadingChanged: {
            if (reading)
                transcript.readItem = entry
            else if (transcript.readItem === entry)
                transcript.readItem = null
        }
        Component.onCompleted: if (reading) transcript.readItem = entry

        RowLayout {
            id: bubbleRow
            x: entry.fromUser ? entry.width - width : 0
            width: entry.messageRow
                ? Math.min(entry.width * (entry.fromUser ? 0.82 : 0.97),
                           Math.max(180, naturalText.implicitWidth + (entry.fromAgent ? 74 : 36),
                                    entry.blocks.length ? entry.width * 0.92 : 0))
                : entry.width
            spacing: 10

            Rectangle {
                visible: !entry.fromUser
                Layout.alignment: Qt.AlignTop
                Layout.topMargin: entry.compactRow ? 3 : 7
                Layout.preferredWidth: 28
                Layout.preferredHeight: entry.completedTurn ? 20 : 28
                radius: 7
                color: entry.reading || entry.fromAgent || entry.awaitingUser ? colors.selected
                    : entry.compactRow ? "transparent" : colors.header
                AgentIcon {
                    anchors.centerIn: parent
                    name: entry.fromAgent ? (surface.state.agentId || "chat-square-text")
                          : ({user: "person", tool: "terminal", plan: "list-check",
                              thought: "clock-history", attachment: "folder2",
                              compaction: "list-check", subagent: "person", child: "person",
                              commands: "terminal", config: "three-dots", mode: "three-dots",
                              usage: "clock-history", terminal: "terminal",
                              auth: "box-arrow-in-right", remote_sessions: "clock-history",
                              result: "list-check"})[entry.entryKind] || "chat-square-text"
                    size: entry.compactRow ? 14 : 16
                }
            }

            Rectangle {
                Layout.fillWidth: true
                implicitHeight: message.implicitHeight + 2 * entry.verticalPadding
                objectName: "agentMessageBubble-" + entry.entryKind
                radius: entry.messageRow ? 14 : 8
                color: entry.compactRow ? "transparent" : entry.awaitingUser ? colors.selected
                    : entry.fromUser ? colors.selected : colors.panel
                border.width: entry.awaitingUser || entry.failed ? 1 : 0
                border.color: entry.failed ? colors.error : colors.toastBorder

                ColumnLayout {
                    id: message
                    width: parent.width - 24
                    x: 12
                    y: entry.verticalPadding
                    spacing: 5

                    RowLayout {
                        visible: !entry.messageRow
                        Layout.fillWidth: true
                        spacing: 9
                        Text {
                            Layout.fillWidth: true
                            text: [entry.entryOrigin, entry.heading].filter(Boolean).join("  ·  ")
                            color: entry.fromAgent ? colors.accent
                                : entry.notice && entry.summarized ? entry.statusColor : colors.muted
                            font.family: host.fontFamily
                            font.pixelSize: entry.messageRow ? 13 : 14
                            font.weight: Font.DemiBold
                            textFormat: Text.PlainText
                            elide: Text.ElideRight
                        }
                        Rectangle {
                            visible: !entry.messageRow && !!statusLabel.text
                            Layout.preferredWidth: Math.min(statusLabel.implicitWidth + 14, 148)
                            Layout.preferredHeight: 22
                            radius: 5
                            color: entry.failed ? colors.errorSurface : colors.panel
                            Text {
                                id: statusLabel
                                anchors.fill: parent
                                anchors.leftMargin: 7
                                anchors.rightMargin: 7
                                horizontalAlignment: Text.AlignHCenter
                                verticalAlignment: Text.AlignVCenter
                                elide: Text.ElideRight
                                text: entry.streaming ? host.tr(msg.AGENT_RUNNING)
                                    : entry.entryKind === "result" ? "" : entry.toolStatus
                                color: entry.statusColor
                                font.family: host.fontFamily
                                font.pixelSize: 13
                                textFormat: Text.PlainText
                            }
                        }
                        AgentButton {
                            visible: entry.hasDetails
                            Layout.preferredHeight: 27
                            text: host.tr(entry.expanded ? msg.AGENT_HIDE_DETAILS : msg.AGENT_DETAILS)
                            glyph: "chevron-right"
                            compact: true
                            colors: surface.colors
                            fontFamily: host.fontFamily
                            onActivated: transcript.toggleDetails(entry)
                        }
                    }
                    AgentReplyText {
                        Layout.fillWidth: true
                        visible: !!sourceText && !entry.summarized && (!entry.thought || entry.expanded)
                        sourceText: entry.entryText
                        color: entry.entryStatus === "refusal" ? colors.error : colors.text
                        font.family: host.fontFamily
                        font.pixelSize: entry.messageRow ? 24 : 21
                        codeSurface: colors.panel
                        codeInk: colors.artText
                        markdown: entry.fromAgent || entry.thought || entry.entryKind === "plan"
                        streaming: entry.streaming
                        animate: transcript.visible && host.active && transcript.follow
                            && (!entry.thought || entry.expanded) && !controller.reducedMotion
                    }
                    Repeater {
                        id: replyBlocks
                        model: entry.inlineDecision || (entry.collapsible && !entry.expanded) ? [] : entry.blocks
                        onItemAdded: Qt.callLater(entry.refreshAudio)
                        onItemRemoved: Qt.callLater(entry.refreshAudio)
                        delegate: AgentReplyBlock {
                            required property var modelData
                            required property int index
                            Layout.fillWidth: true
                            value: modelData
                            actionEnabled: entry.isActionEnabled(modelData)
                            clip: entry.index + ":" + index
                            host: surface.host
                            colors: surface.colors
                            onActivated: entry.invokeAction(modelData)
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        visible: (!entry.collapsible || entry.expanded) && !!entry.entryDetail
                        text: entry.entryDetail
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                        color: colors.muted
                        font.family: ["terminal", "tool"].includes(entry.entryKind) ? "monospace" : host.fontFamily
                        font.pixelSize: 15
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        visible: entry.inlineDecision
                        spacing: 8
                        Item { Layout.fillWidth: true }
                        Repeater {
                            model: entry.inlineDecision ? entry.actions : []
                            delegate: AgentButton {
                                required property var modelData
                                text: modelData.text
                                primary: modelData.arguments.decision === "accept"
                                compact: true
                                colors: surface.colors
                                fontFamily: host.fontFamily
                                onActivated: entry.invokeAction(modelData)
                            }
                        }
                    }
                }
            }
        }
    }
}
