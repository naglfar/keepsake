import QtQuick
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami

// A small count in a rounded box, for the sidebar. Kirigami.Badge does the same, but only
// exists since Kirigami 6.26.
Rectangle {
    id: badge

    property alias text: label.text
    property bool warning: false

    implicitWidth: Math.max(implicitHeight, label.implicitWidth + Kirigami.Units.smallSpacing * 2)
    implicitHeight: label.implicitHeight + Kirigami.Units.smallSpacing
    radius: height / 2
    readonly property color tone: warning ? Kirigami.Theme.neutralTextColor : Kirigami.Theme.highlightColor
    color: Qt.rgba(tone.r, tone.g, tone.b, 0.2)
    border.width: 1
    border.color: tone

    QQC2.Label {
        id: label
        anchors.centerIn: parent
        font: backend.smallFont || Kirigami.Theme.smallFont
        color: Kirigami.Theme.textColor
    }
}
