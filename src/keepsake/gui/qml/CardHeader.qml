import org.kde.kirigamiaddons.formcard as FormCard

// The heading of a card, starting where the text in the card does. Kirigami Addons places it
// further to the left.
FormCard.FormHeader {
    leftPadding: Sizes.cardPadding + (cardWidthRestricted ? 1 : 0)  // 1: the card's border
    rightPadding: leftPadding
}
