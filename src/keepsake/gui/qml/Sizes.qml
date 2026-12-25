pragma Singleton

import QtQuick
import org.kde.kirigami as Kirigami

// Sizes that several files share, named by what they are for. Anything else takes Kirigami's
// units directly: smallSpacing, largeSpacing and gridUnit, which grows with the font.
QtObject {
    // The widest a card gets. Kirigami Addons has the same number, but only inside its cards.
    readonly property real cardWidth: Kirigami.Units.gridUnit * 30
    // The cards of a page that lists settings: a row has a name, a value, the value before and
    // the default.
    readonly property real settingsWidth: Kirigami.Units.gridUnit * 45
    // From the edge of a card to its text, as Kirigami Addons has it.
    readonly property real cardPadding: Kirigami.Units.largeSpacing + Kirigami.Units.smallSpacing
    // Above the first heading of a page, which has some space of its own: about as much as it
    // has to the side in a narrow window.
    readonly property real pageTop: Kirigami.Units.largeSpacing
    // Above a heading that has smaller headings below it. More than between the two, so that it
    // does not seem to belong to the card before it.
    readonly property real sectionTop: Kirigami.Units.gridUnit * 1.5
    // The space a card keeps to the edges of a narrow window.
    readonly property real cardMargin: Kirigami.Units.largeSpacing
    // How wide a card gets in something this wide.
    function cardWidthIn(width, limit) {
        return Math.max(0, Math.min(limit, width - cardMargin * 2))
    }
    // A column of cards next to another one: a little more than a card, as it only gets its
    // round corners when it has space around it.
    readonly property real columnWidth: cardWidth + Kirigami.Units.gridUnit

    // Kirigami makes a dialog as wide as its text in one line, up to the whole window.
    readonly property real dialogWidth: Kirigami.Units.gridUnit * 26
    // One with a list, whose rows should fit in one line.
    readonly property real wideDialogWidth: Kirigami.Units.gridUnit * 34
    // Around the content and the buttons of a dialog; twice what Kirigami has.
    readonly property real dialogPadding: Kirigami.Units.largeSpacing * 2
}
