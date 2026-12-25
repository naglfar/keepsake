import QtQuick
import org.kde.kirigami as Kirigami

// Marks a row of a card, or the whole card, in the color of the badge in the sidebar that leads to
// it: a stripe on the left, and behind the text a trace of the color, as more would make the text
// harder to read. Goes into the row; for a whole card, into its first row.
Item {
    id: tint

    // MessageType, as for the badge. Information leaves the row as it is.
    property int type: Kirigami.MessageType.Information
    property bool wholeCard: false
    // What is directly in the card, if the tint is further inside.
    property Item row: parent

    readonly property Item area: wholeCard ? row.parent : row
    // At the ends of the card, to follow its round corners.
    readonly property bool first: wholeCard || row.y === 0
    readonly property bool last: wholeCard || row.y + row.height >= row.parent.height - 1

    visible: type !== Kirigami.MessageType.Information
    z: -2  // behind the background of the row, which shows hovering and pressing
    width: area.width
    height: area.height

    readonly property color tone: root.toneOf(type, Kirigami.Theme)
    readonly property real stripe: 4
    readonly property real round: Math.max(0, Kirigami.Units.cornerRadius - 1)  // 1: the border

    // Rectangle has single corners only since Qt 6.7.
    component Area: Kirigami.ShadowedRectangle {
        property real leftRound: tint.round
        property real rightRound: tint.round
        anchors.fill: parent
        corners {
            topLeftRadius: tint.first ? leftRound : 0
            topRightRadius: tint.first ? rightRound : 0
            bottomLeftRadius: tint.last ? leftRound : 0
            bottomRightRadius: tint.last ? rightRound : 0
        }
    }

    // Lies below the other area, which leaves only the stripe of it to be seen.
    Area {
        anchors.rightMargin: tint.width / 2
        rightRound: 0
        color: tint.tone
    }
    Area {
        anchors.leftMargin: tint.stripe
        leftRound: Math.max(0, tint.round - tint.stripe)
        // Mixed with the background: lighter than the badge on a light one, darker on a dark one.
        color: Kirigami.ColorUtils.tintWithAlpha(Kirigami.Theme.backgroundColor, tint.tone, 0.04)
    }
}
