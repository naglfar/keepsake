import org.kde.kirigamiaddons.formcard as FormCard

// A card that keeps some space to the edges of a narrow window. One of Kirigami Addons fills the
// window then, without sides and round corners.
FormCard.FormCard {
    // The widest it gets.
    property real limit: Sizes.cardWidth
    maximumWidth: Sizes.cardWidthIn(width, limit)
}
