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

    title: "Save a backup"
    padding: 0
    preferredWidth: root.dialogWidth
    maximumWidth: root.dialogWidth
    standardButtons: Kirigami.Dialog.Save | Kirigami.Dialog.Cancel

    property var chosen: []

    // Themes from the distribution's packages are only named in a backup.
    function leftOut(id) {
        const names = root.system && root.system.designs_outside[id]
        return names ? "\nNot included: %1. Install them on the new system before restoring.".arg(names.join(", ")) : ""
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
                text: modelData.title
                description: (modelData.favourites
                    ? root.count(modelData.keys, "favourite")
                    : root.count(modelData.keys, "setting")
                        + (modelData.files > 0 ? ", " + root.count(modelData.files, "file") + ", " + modelData.size : ""))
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
            text: "Include files from the KDE Store"
            description: "Then a restore can install them itself; the backup gets larger."
        }
    }

    FileDialog {
        id: fileDialog
        title: "Save backup"
        fileMode: FileDialog.SaveFile
        nameFilters: ["Keepsake backups (*.keepsake.tar.gz)", "All files (*)"]
        selectedFile: "file://" + backend.suggestedName
        onAccepted: root.save(selectedFile.toString(), dialog.chosen, bundle.checked)
    }
}
