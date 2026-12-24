import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

// A question before something is done, with more space than Kirigami.PromptDialog has by itself:
// around the content and the buttons, and between the title and the text.
Kirigami.PromptDialog {
    id: question

    // In place of ``subtitle``, which would stick to the title.
    property list<string> paragraphs
    readonly property real space: Kirigami.Units.largeSpacing * 2

    maximumWidth: root.dialogWidth
    standardButtons: Kirigami.Dialog.Ok | Kirigami.Dialog.Cancel
    contentPadding: space
    contentBottomPadding: 0
    Component.onCompleted: footer.padding = space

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
