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
    // How the row is marked, as the type of a Tint.
    property alias mark: tint.type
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
    // Where the card is, without its border.
    Item {
        id: area
        readonly property real side: Math.round((slice.width - card.maximumWidth) / 2) + 1
        anchors {
            fill: parent
            leftMargin: side
            rightMargin: side
            topMargin: slice.first ? 1 : 0
            bottomMargin: slice.last ? 1 : 0
        }

        Tint {
            id: tint
            first: slice.first
            last: slice.last
        }
    }
    Item {
        id: inside
        readonly property real margin: area.side + Sizes.cardPadding
        anchors {
            fill: parent
            leftMargin: margin
            rightMargin: margin
        }
    }
}
