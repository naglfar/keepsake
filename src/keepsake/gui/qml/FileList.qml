import QtQuick
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami

// The files a question is about, shown on request: most users decide without them, and there can
// be thousands. The list scrolls by itself, so the question above and the buttons stay in place.
Rectangle {
    id: list

    // Rows of { text, heading }: a heading, then the paths below it.
    property var rows: []
    property bool expanded: false

    visible: expanded && rows.length > 0
    implicitHeight: Math.min(view.contentHeight, Kirigami.Units.gridUnit * 12) + border.width * 2
    color: "transparent"
    radius: Kirigami.Units.cornerRadius
    border.width: 1
    border.color: Kirigami.ColorUtils.linearInterpolation(
        Kirigami.Theme.backgroundColor, Kirigami.Theme.textColor, Kirigami.Theme.frameContrast)

    QQC2.ScrollView {
        // Not by anchors: those only count once all is made. Until then it would be as high as its
        // content, and change while Qt makes the header and footer, which Qt complains about.
        x: list.border.width
        y: x
        width: Math.max(0, list.width - x * 2)
        height: Math.max(0, list.height - y * 2)

        ListView {
            id: view
            clip: true
            model: list.expanded ? list.rows : []
            header: Item { height: Kirigami.Units.largeSpacing }
            footer: Item { height: Kirigami.Units.largeSpacing }
            delegate: QQC2.Label {
                required property var modelData
                required property int index
                width: ListView.view.width
                topPadding: modelData.heading && index > 0 ? Kirigami.Units.largeSpacing : 0
                leftPadding: Kirigami.Units.largeSpacing + Kirigami.Units.smallSpacing
                rightPadding: leftPadding
                text: modelData.text
                textFormat: Text.PlainText
                color: modelData.heading ? Kirigami.Theme.textColor : Kirigami.Theme.disabledTextColor
                wrapMode: modelData.heading ? Text.Wrap : Text.WrapAnywhere
            }
        }
    }
}
