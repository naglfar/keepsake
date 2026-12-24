import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import org.kde.kirigamiaddons.formcard as FormCard

// All restores and layout changes made on this system: one row each, however often it was
// undone and brought back since.
FormCard.FormCardPage {
    id: page

    title: i18n("All restores")
    // The way back in front of the title, where Kirigami has it. Its own arrow needs the overview
    // to stay on the page stack, and that would be seen sliding over the sidebar.
    titleDelegate: RowLayout {
        spacing: Kirigami.Units.smallSpacing
        QQC2.ToolButton {
            text: i18n("Back")
            icon.name: mirrored ? "go-previous-symbolic-rtl" : "go-previous-symbolic"
            display: QQC2.AbstractButton.IconOnly
            QQC2.ToolTip.text: text
            QQC2.ToolTip.visible: hovered
            QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
            onClicked: root.show("general")
        }
        Kirigami.Heading {
            Layout.fillWidth: true
            text: page.title
            maximumLineCount: 1
            elide: Text.ElideRight
            textFormat: Text.PlainText
        }
    }

    Shortcut {
        sequences: [StandardKey.Back]
        onActivated: root.show("general")
    }

    readonly property var restores: backend.restores()

    FormCard.FormHeader {
        title: i18n("Undo one, or bring it back")
    }
    FormCard.FormCard {
        Repeater {
            model: page.restores
            delegate: FormCard.FormButtonDelegate {
                required property var modelData
                icon.name: modelData.undone ? "edit-redo" : "edit-undo"
                text: modelData.title
                description: [
                    modelData.undone ? i18nc("state of a restore", "Undone")
                        : modelData.stopped ? i18nc("state of a restore", "Stopped part-way")
                        : i18nc("state of a restore", "In effect"),
                    i18np("%1 file changed", "%1 files changed", modelData.changed),
                    modelData.added > 0 ? i18np("%1 file added", "%1 files added", modelData.added) : ""
                ].filter(s => s).join(" · ")
                onClicked: root.askUndo(modelData.folder)
            }
        }
        FormCard.FormButtonDelegate {
            icon.name: "folder-open"
            text: i18n("Open the folder with all backups")
            onClicked: backend.openBackups()
        }
    }
    FormCard.FormSectionText {
        text: i18n("Each is undone from its own backup. If later ones have changed the same files, the question before the undo says so.")
    }
}
