// SPDX-License-Identifier: GPL-2.0-or-later
/*
[INPUT]: 依赖窗口提供的系统状态、时钟、主题与可用宽度。
[OUTPUT]: 绘制输入法、无线、电池与时间；桌面可传入忙碌文本。
[POS]: DesktopHeader 的状态视图；提供固定状态占用的宽度。
[PROTOCOL]: Update this header on change, then check AGENTS.md
*/
import QtQuick

Row {
    id: statusBar
    objectName: "statusBar"
    height: 36
    spacing: 24

    required property var colors
    required property string fontFamily
    required property var snapshot
    required property string clockText
    required property string inputMethodLabel
    required property string bluetoothLabel
    required property real availableWidth
    property string inputMethodText: ""
    property string busyLabel: ""
    property Item hoverSurface: null
    readonly property var wifiIndicators: snapshot.wifiIndicators || []
    readonly property var bluetooth: snapshot.bluetooth || ({})
    readonly property var battery: snapshot.battery || ({})
    readonly property bool bluetoothPowered: bluetooth.available === true && bluetooth.powered === true
    readonly property real essentialWidth: wirelessStatus.width + batteryStatus.width + statusClock.width
        + spacing * (Number(wirelessStatus.visible) + Number(batteryStatus.visible))
    readonly property real availableExtraWidth: availableWidth - essentialWidth
    Text {
        visible: statusBar.busyLabel !== "" && width > 0
        anchors.verticalCenter: parent.verticalCenter
        width: Math.min(implicitWidth, 280, Math.max(0, statusBar.availableExtraWidth - statusBar.spacing
            - (inputMethodStatus.visible ? inputMethodStatus.width + statusBar.spacing : 0)))
        textFormat: Text.PlainText; elide: Text.ElideRight
        text: statusBar.busyLabel
        font.family: statusBar.fontFamily; font.pixelSize: 24; color: statusBar.colors.accent
    }
    Row {
        id: inputMethodStatus
        objectName: "inputMethodStatus"
        anchors.verticalCenter: parent.verticalCenter
        readonly property string methodStatus: statusBar.inputMethodText
        readonly property real iconSpace: inputMethodIcon.width + spacing
        spacing: 8
        width: Math.min(200, iconSpace + inputMethodLabel.implicitWidth,
                        Math.max(0, statusBar.availableExtraWidth - statusBar.spacing))
        visible: methodStatus !== "" && width >= iconSpace + Math.min(24, inputMethodLabel.implicitWidth)
        Accessible.role: Accessible.StaticText
        Accessible.name: statusBar.inputMethodLabel + " · " + methodStatus

        Image {
            id: inputMethodIcon
            width: 24; height: 24
            anchors.verticalCenter: parent.verticalCenter
            source: inputMethodStatus.visible ? "image://desktop/" + encodeURIComponent(
                "udeck-setting:keyboard-fill/" + statusBar.colors.muted.toString()) : ""
            Accessible.ignored: true
        }
        Text {
            id: inputMethodLabel
            anchors.verticalCenter: parent.verticalCenter
            width: Math.max(0, parent.width - parent.iconSpace)
            text: inputMethodStatus.methodStatus
            textFormat: Text.PlainText
            elide: Text.ElideRight
            font.family: statusBar.fontFamily; font.pixelSize: 20; font.weight: Font.Medium
            color: statusBar.colors.text
            Accessible.ignored: true
        }
    }
    Row {
        id: wirelessStatus
        visible: statusBar.wifiIndicators.length > 0 || !!statusBar.snapshot.wifiSummary || statusBar.bluetoothPowered
        anchors.verticalCenter: parent.verticalCenter
        spacing: 16
        Row {
            spacing: 12
            Repeater {
                model: statusBar.wifiIndicators
                delegate: WirelessStatusIcon {
                    required property var modelData
                    width: 32; height: 32
                    colors: statusBar.colors; fontFamily: statusBar.fontFamily
                    hoverSurface: statusBar.hoverSurface
                    kind: modelData.kind || "wifi"
                    deviceId: modelData.id
                    status: modelData.status
                    signalLevel: modelData.level
                    strengthKnown: typeof modelData.strength === "number"
                    description: modelData.label
                }
            }
            WirelessStatusIcon {
                visible: statusBar.wifiIndicators.length === 0 && !!statusBar.snapshot.wifiSummary
                width: 32; height: 32
                colors: statusBar.colors; fontFamily: statusBar.fontFamily
                hoverSurface: statusBar.hoverSurface
                status: "unavailable"
                description: statusBar.snapshot.wifiSummary || ""
            }
        }
        WirelessStatusIcon {
            visible: statusBar.bluetoothPowered
            width: 32; height: 32
            colors: statusBar.colors; fontFamily: statusBar.fontFamily
            hoverSurface: statusBar.hoverSurface
            kind: "bluetooth"
            description: statusBar.bluetoothLabel
        }
    }
    Row {
        id: batteryStatus
        objectName: "batteryStatus"
        visible: statusBar.snapshot.battery !== undefined
        anchors.verticalCenter: parent.verticalCenter
        spacing: 8
        Rectangle {
            width: 31; height: 19; radius: 4; color: "transparent"; border.color: statusBar.colors.muted; border.width: 2
            anchors.verticalCenter: parent.verticalCenter
            Rectangle { x: 4; y: 4; height: 11; width: Math.max(1, 23 * (statusBar.battery.capacity || 0) / 100); radius: 1; color: statusBar.battery.charging ? statusBar.colors.accent : statusBar.colors.muted }
            Rectangle { x: 32; y: 6; width: 3; height: 7; radius: 1; color: statusBar.colors.muted }
        }
        Text { textFormat: Text.PlainText; text: statusBar.battery.available ? statusBar.battery.capacity + "%" : "—"; font.family: statusBar.fontFamily; font.pixelSize: 24; color: statusBar.colors.muted }
    }
    Text { id: statusClock; objectName: "statusClock"; anchors.verticalCenter: parent.verticalCenter; textFormat: Text.PlainText; text: statusBar.clockText; font.family: statusBar.fontFamily; font.pixelSize: 24; font.weight: Font.Medium; color: statusBar.colors.text }
}
