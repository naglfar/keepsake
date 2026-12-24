import org.kde.kirigamiaddons.formcard as FormCard

// The heading of a card, starting where the text in the card does. Kirigami Addons places it
// further to the left.
FormCard.FormHeader {
    property real limit: Sizes.cardWidth  // that of the card
    maximumWidth: Sizes.cardWidthIn(width, limit)
    leftPadding: Sizes.cardPadding + 1  // 1: the card's border
    rightPadding: leftPadding
}
