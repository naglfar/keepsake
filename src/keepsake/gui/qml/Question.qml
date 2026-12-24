import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

// A question before something is done, with more space than Kirigami.PromptDialog has by itself:
// around the content and the buttons, and between the title and the text.
Kirigami.PromptDialog {
    id: question

    // In place of ``subtitle``, which would stick to the title.
    property list<string> paragraphs
    // What the button that goes ahead says: what it does, instead of "OK".
    required property string acceptText

    maximumWidth: Sizes.dialogWidth
    standardButtons: Kirigami.Dialog.Ok | Kirigami.Dialog.Cancel
    contentPadding: Sizes.dialogPadding
    contentBottomPadding: 0
    Component.onCompleted: footer.padding = Sizes.dialogPadding
    // Still the OK button, only named otherwise, so that it stays in its usual place.
    onAboutToShow: {
        standardButton(Kirigami.Dialog.Ok).text = acceptText
        // KDE's style gives each button at most the same share of the space, which cuts off a
        // long text next to a short one.
        for (const which of [Kirigami.Dialog.Ok, Kirigami.Dialog.Cancel]) {
            const button = standardButton(which)
            button.width = Qt.binding(() => Math.ceil(button.implicitWidth))
        }
    }

    // Closer to each other than to the title, so that they read as one text.
    ColumnLayout {
        Layout.fillWidth: true
        Layout.topMargin: Kirigami.Units.largeSpacing
        spacing: Kirigami.Units.largeSpacing

        Repeater {
            model: question.paragraphs
            delegate: Kirigami.SelectableLabel {
                required property string modelData
                Layout.fillWidth: true
                text: modelData
                textFormat: TextEdit.PlainText
                wrapMode: TextEdit.Wrap
            }
        }
    }
}
