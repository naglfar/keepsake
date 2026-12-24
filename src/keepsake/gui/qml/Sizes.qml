pragma Singleton

import QtQuick
import org.kde.kirigami as Kirigami

// Sizes that several files share, named by what they are for. Anything else takes Kirigami's
// units directly: smallSpacing, largeSpacing and gridUnit, which grows with the font.
QtObject {
    // The widest a card gets. Kirigami Addons has the same number, but only inside its cards.
    readonly property real cardWidth: Kirigami.Units.gridUnit * 30
    // From the edge of a card to its text, as Kirigami Addons has it.
    readonly property real cardPadding: Kirigami.Units.largeSpacing + Kirigami.Units.smallSpacing
    // A column of cards next to another one: a little more than a card, as it only gets its
    // round corners when it has space around it.
    readonly property real columnWidth: cardWidth + Kirigami.Units.gridUnit

    // Kirigami makes a dialog as wide as its text in one line, up to the whole window.
    readonly property real dialogWidth: Kirigami.Units.gridUnit * 26
    // Around the content and the buttons of a dialog; twice what Kirigami has.
    readonly property real dialogPadding: Kirigami.Units.largeSpacing * 2
}
