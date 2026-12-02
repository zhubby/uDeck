/*
[INPUT]: 依赖界面主题、窗口标题、系统状态和可选指针入口。
[OUTPUT]: 统一绘制桌面和内置应用的品牌、设备名及状态栏。
[POS]: 顶栏布局由本组件定义。窗口提供标题和实时状态。
[PROTOCOL]: Update this header on change, then check AGENTS.md
*/
import QtQuick
import QtQuick.Window

Rectangle {
    id: header
    objectName: "appHeader"
    implicitHeight: 80
    color: palette.background

    required property string title
    required property string theme
    required property string fontFamily
    required property var snapshot
    required property string inputMethodLabel
    required property string bluetoothLabel
    property string subtitle: "uConsole"
    property string clockText: ""
    property string inputMethodText: snapshot.inputMethod || ""
    property Item hoverSurface: null
    property string localClock: Qt.formatTime(new Date(), "HH:mm")
    readonly property int margin: 28

    ThemePalette { id: palette; theme: header.theme }

    Timer {
        interval: 1000
        repeat: true
        running: header.visible && header.Window.active && !header.clockText && !header.snapshot.clock
        triggeredOnStart: true
        onTriggered: header.localClock = Qt.formatTime(new Date(), "HH:mm")
    }

    Row {
        id: brand
        x: header.margin
        y: 22
        spacing: 13

        BrandLogo {
            colors: palette
            width: 34; height: 34
            anchors.verticalCenter: parent.verticalCenter
        }
        Text {
            objectName: "headerTitle"
            width: Math.min(implicitWidth, Math.max(0, header.width - header.margin * 3
                - status.essentialWidth - 34 - 1 - deviceName.width - brand.spacing * 3))
            text: header.title
            textFormat: Text.PlainText
            elide: Text.ElideRight
            font.family: header.fontFamily
            font.pixelSize: 31
            font.weight: Font.DemiBold
            color: palette.text
        }
        Rectangle {
            width: 1; height: 24
            color: palette.headerDivider
            anchors.verticalCenter: parent.verticalCenter
        }
        Text {
            id: deviceName
            text: header.subtitle
            textFormat: Text.PlainText
            font.family: header.fontFamily
            font.pixelSize: 24
            color: palette.muted
            anchors.verticalCenter: parent.verticalCenter
        }
    }

    SystemStatusBar {
        id: status
        anchors.right: parent.right
        anchors.rightMargin: header.margin
        y: 24
        colors: palette
        fontFamily: header.fontFamily
        snapshot: header.snapshot
        clockText: header.clockText || snapshot.clock || header.localClock
        inputMethodText: header.inputMethodText
        inputMethodLabel: header.inputMethodLabel
        bluetoothLabel: header.bluetoothLabel
        busyLabel: snapshot.busy ? snapshot.busyLabel : ""
        hoverSurface: header.hoverSurface || statusPointer
        availableWidth: header.width - header.margin * 3 - brand.width
    }

    MouseArea {
        id: statusPointer
        anchors.fill: status
        enabled: !header.hoverSurface
        acceptedButtons: Qt.NoButton
        hoverEnabled: true
    }
}
