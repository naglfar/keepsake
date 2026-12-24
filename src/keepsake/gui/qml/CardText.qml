import QtQuick.Layouts
import org.kde.kirigamiaddons.formcard as FormCard

// An explanation between the heading of a card and the card, starting where the text in the
// card does. Kirigami Addons places it at the edge of the card and further from the heading.
FormCard.FormSectionText {
    property real limit: Sizes.cardWidth  // that of the card
    Layout.maximumWidth: parent ? Sizes.cardWidthIn(parent.width, limit) : limit
    Layout.topMargin: 0  // the heading has some space below it
    Layout.leftMargin: 0
    Layout.rightMargin: 0
    leftPadding: Sizes.cardPadding + 1  // 1: the card's border
    rightPadding: leftPadding
}
