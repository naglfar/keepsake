import QtQuick
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami

// A small count in a rounded box, for the sidebar. Kirigami.Badge does the same, but only
// exists since Kirigami 6.26.
Rectangle {
    id: badge

    property alias text: label.text
    // MessageType: Information for a mere count, Warning if something is left behind, Error if
    // nothing can go on without an answer.
    property int type: Kirigami.MessageType.Information

    implicitWidth: Math.max(implicitHeight, label.implicitWidth + Kirigami.Units.smallSpacing * 2)
    implicitHeight: label.implicitHeight + Kirigami.Units.smallSpacing
    radius: height / 2
    readonly property color tone: {
        switch (type) {
        case Kirigami.MessageType.Error:
            return Kirigami.Theme.negativeTextColor
        case Kirigami.MessageType.Warning:
            return Kirigami.Theme.neutralTextColor
        default:
            return Kirigami.Theme.highlightColor
        }
    }
    // Not see-through: it has to be readable on a highlighted entry, too.
    color: Kirigami.ColorUtils.tintWithAlpha(Kirigami.Theme.backgroundColor, tone, 0.2)
    border.width: 1
    border.color: tone

    QQC2.Label {
        id: label
        anchors.centerIn: parent
        font: backend.smallFont || Kirigami.Theme.smallFont
        color: Kirigami.Theme.textColor
    }
}
