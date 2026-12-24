import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import QtQuick.Dialogs
import org.kde.kirigami as Kirigami
import org.kde.kirigamiaddons.formcard as FormCard

// What goes into a backup, asked when saving, like the Global Theme KCM asks what to apply.
// A Kirigami.Dialog with form delegates: FormCard.FormCardDialog makes Qt warn about an
// event filter across threads as soon as it is loaded.
Kirigami.Dialog {
    id: dialog

    title: i18n("Save backup")
    padding: 0
    preferredWidth: Sizes.dialogWidth
    maximumWidth: Sizes.dialogWidth
    standardButtons: Kirigami.Dialog.Save | Kirigami.Dialog.Cancel

    // The title and the rows in line with each other, as in a Question.
    Component.onCompleted: {
        header.leftPadding = header.rightPadding = Sizes.dialogPadding
        footer.padding = Sizes.dialogPadding
    }

    property var chosen: []

    // Themes from the distribution's packages are only named in a backup.
    function leftOut(id) {
        const names = root.system && root.system.designs_outside[id]
        return names ? "\n" + i18n("Not included: %1. Install them on the new system before restoring.", names.join(", ")) : ""
    }

    onOpened: chosen = root.categories.filter(c => c.section !== "applications" || c.keys > 0 || c.files > 0).map(c => c.id)
    onAccepted: fileDialog.open()

    ColumnLayout {
        spacing: 0

        Repeater {
            model: root.categories.filter(c => c.section !== "applications" || c.keys > 0 || c.files > 0)
            delegate: FormCard.FormCheckDelegate {
                required property var modelData
                Layout.fillWidth: true
                horizontalPadding: Sizes.dialogPadding
                text: modelData.title
                description: (modelData.favorites
                    ? root.favorites(modelData.keys)
                    : [root.settings(modelData.keys)]
                        .concat(modelData.files > 0 ? [root.files(modelData.files), modelData.size] : []).join(", "))
                    + dialog.leftOut(modelData.id)
                checked: dialog.chosen.indexOf(modelData.id) >= 0
                onToggled: {
                    const ids = dialog.chosen.filter(x => x !== modelData.id)
                    if (checked) {
                        ids.push(modelData.id)
                    }
                    dialog.chosen = ids
                }
            }
        }

        FormCard.FormDelegateSeparator {}

        FormCard.FormSwitchDelegate {
            id: bundle
            Layout.fillWidth: true
            horizontalPadding: Sizes.dialogPadding
            text: i18n("Include files from the KDE Store")
            description: i18n("This way, they can be installed during the restore. Increases backup size.")
        }
    }

    FileDialog {
        id: fileDialog
        title: i18n("Save backup")
        fileMode: FileDialog.SaveFile
        nameFilters: root.backupFilters
        selectedFile: "file://" + backend.suggestedName
        onAccepted: root.save(selectedFile.toString(), dialog.chosen, bundle.checked)
    }
}
