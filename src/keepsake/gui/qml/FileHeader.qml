import QtQuick
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami

// The heading of a card with the settings of one file, looking like a CardHeader. With a url,
// the path in it opens the file or its folder; CardHeader does not tell of clicks on links.
Item {
    id: header

    property string text: ""
    property string url: ""
    property string place: ""  // how the text has its path
    property bool folder: false  // the url is that of the folder of the file
    property real limit: Sizes.cardWidth  // that of the card

    readonly property bool opens: url !== "" && text.indexOf(place) >= 0

    implicitHeight: label.implicitHeight

    Kirigami.Theme.colorSet: Kirigami.Theme.View
    Kirigami.Theme.inherit: false

    function escaped(text) {
        return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/ {2}/g, " &nbsp;")
    }

    // Underlined only when pointed at: a page can have many headings.
    function linked(underlined) {
        const at = text.indexOf(place)
        const style = `color:${Kirigami.Theme.textColor};text-decoration:${underlined ? "underline" : "none"}`
        return escaped(text.slice(0, at)) + `<a href='${url}' style='${style}'>${escaped(place)}</a>`
            + escaped(text.slice(at + place.length))
    }

    QQC2.Label {
        id: label
        anchors.horizontalCenter: parent.horizontalCenter
        width: Math.min(parent.width, Sizes.cardWidthIn(parent.width, header.limit))
        topPadding: Kirigami.Units.largeSpacing + Kirigami.Units.smallSpacing
        bottomPadding: Kirigami.Units.smallSpacing
        leftPadding: Sizes.cardPadding + 1  // 1: the card's border
        rightPadding: leftPadding
        text: header.opens ? header.linked(hover.hovered || activeFocus) : header.text
        textFormat: header.opens ? Text.RichText : Text.PlainText
        font.weight: Font.DemiBold
        wrapMode: Text.WordWrap
        Accessible.role: Accessible.Heading
        Accessible.name: header.text

        activeFocusOnTab: header.opens
        Keys.onReturnPressed: if (header.opens) Qt.openUrlExternally(header.url)
        Keys.onEnterPressed: if (header.opens) Qt.openUrlExternally(header.url)
        onLinkActivated: link => Qt.openUrlExternally(link)

        HoverHandler {
            id: hover
            cursorShape: label.hoveredLink ? Qt.PointingHandCursor : Qt.ArrowCursor
        }
        QQC2.ToolTip.visible: label.hoveredLink !== ""
        QQC2.ToolTip.text: (header.folder ? i18n("Open containing folder") : i18n("Open file"))
        QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
    }
}
