import QtQuick.Layouts
import org.kde.kirigamiaddons.formcard as FormCard

// An explanation above or below a card, starting where the text in the card does. Kirigami
// Addons places it at the edge of the card.
FormCard.FormSectionText {
    Layout.leftMargin: 0
    Layout.rightMargin: 0
    // 1: the card's border, which a card that fills the window does not have.
    leftPadding: Sizes.cardPadding + (parent && parent.width > Layout.maximumWidth ? 1 : 0)
    rightPadding: leftPadding
}
