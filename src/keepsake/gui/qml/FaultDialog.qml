import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami

// A fault of Keepsake's own, with what to report about it. The details are shown in full, so
// that users see what they pass on.
Kirigami.PromptDialog {
    id: dialog

    property string details
    property bool copied: false

    function show(text) {
        details = text
        copied = false
        open()
    }

    title: i18n("Unexpected error")
    maximumWidth: Sizes.dialogWidth
    preferredWidth: Sizes.dialogWidth
    standardButtons: Kirigami.Dialog.Close
    contentPadding: Sizes.dialogPadding
    contentBottomPadding: 0
    Component.onCompleted: footer.padding = Sizes.dialogPadding

    ColumnLayout {
        Layout.fillWidth: true
        Layout.topMargin: Kirigami.Units.largeSpacing
        spacing: Kirigami.Units.largeSpacing

        QQC2.Label {
            Layout.fillWidth: true
            text: i18n("Please report it on GitHub with these details. They can contain names of your files.")
            wrapMode: Text.Wrap
        }
        QQC2.ScrollView {
            Layout.fillWidth: true
            Layout.preferredHeight: Kirigami.Units.gridUnit * 14

            QQC2.TextArea {
                text: dialog.details
                textFormat: TextEdit.PlainText
                readOnly: true
                wrapMode: TextEdit.Wrap
                font.family: "monospace"
            }
        }
    }

    footerLeadingComponent: RowLayout {
        spacing: Kirigami.Units.smallSpacing

        QQC2.Button {
            icon.name: dialog.copied ? "dialog-ok" : "edit-copy"
            text: dialog.copied ? i18nc("the details are", "Copied") : i18n("Copy details")
            onClicked: {
                backend.copyText(dialog.details)
                dialog.copied = true
            }
        }
        // Without the details in the address: what is passed on is up to the user.
        QQC2.Button {
            icon.name: "open-link-symbolic"
            text: i18n("Open GitHub")
            onClicked: Qt.openUrlExternally(root.website + "/issues/new?template=bug_report.yml")
        }
    }
}
