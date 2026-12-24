import QtQuick
import org.kde.kirigami as Kirigami

// One row of a list that is drawn as cards. A FormCard would have to hold all its rows at once,
// and a category can have thousands; a list only makes those that are on the screen. So each row
// has an empty card behind it, larger than the row, and shows only its own part of that.
Item {
    id: slice

    // Whether the card starts or ends with this row.
    property bool first: false
    property bool last: false
    property alias limit: card.limit
    default property alias content: inside.data

    Kirigami.Theme.colorSet: Kirigami.Theme.View
    Kirigami.Theme.inherit: false

    Item {
        readonly property real shadow: Kirigami.Units.largeSpacing
        anchors {
            fill: parent
            topMargin: slice.first ? -shadow : 0
            bottomMargin: slice.last ? -shadow : 0
        }
        clip: true

        Card {
            id: card
            readonly property real beyond: Kirigami.Units.gridUnit
            anchors {
                fill: parent
                topMargin: slice.first ? parent.shadow : -beyond
                bottomMargin: slice.last ? parent.shadow : -beyond
            }
        }
    }
    Item {
        id: inside
        readonly property real margin: Math.round((slice.width - card.maximumWidth) / 2)
            + Sizes.cardPadding + 1  // 1: the border
        anchors {
            fill: parent
            leftMargin: margin
            rightMargin: margin
        }
    }
}
