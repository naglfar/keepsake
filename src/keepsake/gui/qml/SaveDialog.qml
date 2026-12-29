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
    preferredWidth: Sizes.wideDialogWidth
    maximumWidth: Sizes.wideDialogWidth
    standardButtons: Kirigami.Dialog.Save | Kirigami.Dialog.Cancel

    // The title and the rows in line with each other, as in a Question.
    Component.onCompleted: {
        header.leftPadding = header.rightPadding = Sizes.dialogPadding
        footer.padding = Sizes.dialogPadding
    }

    property var chosen: []
    // Applications without any settings are not listed, but saved as well: so the backup says
    // that they had none, and a restore can tell.
    readonly property var listed: root.categories.filter(c => c.section !== "applications" || c.keys > 0 || c.files > 0)
    readonly property var unlisted: root.categories.filter(c => listed.indexOf(c) < 0).map(c => c.id)

    // Files that settings of the chosen categories name.
    readonly property var homeFiles: root.system
        ? root.system.home_files.filter(f => f.categories.some(c => chosen.indexOf(c) >= 0)).map(f => f.path) : []

    function namesOf(files) {
        const names = files.slice(0, 3).join(", ")
        return files.length > 3 ? i18nc("%1 are file names, %2 a number", "%1 and %2 more", names, files.length - 3) : names
    }

    // Themes from the distribution's packages are only named in a backup.
    function leftOut(id) {
        const names = root.system && root.system.designs_outside[id]
        return names ? "\n" + i18n("Not included: %1. Install them on the new system before restoring.", names.join(", ")) : ""
    }

    onAboutToShow: {
        chosen = listed.map(c => c.id)
        standardButton(Kirigami.Dialog.Save).enabled = Qt.binding(() => chosen.length > 0)
    }
    onAccepted: fileDialog.open()

    ColumnLayout {
        spacing: 0

        Kirigami.InlineMessage {
            Layout.fillWidth: true
            position: Kirigami.InlineMessage.Position.Header
            visible: !!root.system && root.system.passwords.some(c => dialog.chosen.indexOf(c) >= 0)
            type: Kirigami.MessageType.Warning
            text: i18n("Your proxy settings contain a password in plain text. It will be included in the backup, so keep it private.")
        }

        Repeater {
            model: dialog.listed
            delegate: FormCard.FormCheckDelegate {
                required property var modelData
                Layout.fillWidth: true
                horizontalPadding: Sizes.dialogPadding
                text: modelData.title
                description: [root.summary(modelData.id, true), modelData.files > 0 ? modelData.size.replace(" ", "\u00a0") : ""].filter(s => s).join(", ")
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
            id: include
            Layout.fillWidth: true
            horizontalPadding: Sizes.dialogPadding
            visible: dialog.homeFiles.length > 0
            checked: true
            text: i18n("Include fonts, scripts, sounds and wallpapers")
            description: i18n("This adds: %1. If a script needs other files, those are not included.", dialog.namesOf(dialog.homeFiles))
        }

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
        onAccepted: dialog.saveAs(selectedFile.toString())
    }

    // The file dialog's answer; it is asked again if that would replace something.
    function saveAs(file) {
        replace.file = file
        replace.name = backend.replacedBy(file)
        if (replace.name) {
            replace.open()
        } else {
            save(file)
        }
    }

    function save(file) {
        root.save(file, chosen.concat(unlisted), bundle.checked, include.checked)
    }

    // The file dialog asks this by itself, but not if the suffix was left to Keepsake.
    Question {
        id: replace
        property string file
        property string name
        parent: dialog.parent
        title: i18n("Replace the existing backup?")
        paragraphs: [i18nc("%1 is a file name", "%1 is already in this folder. Its content will be lost.", name)]
        acceptText: i18nc("a button", "Replace")
        onAccepted: dialog.save(file)
        onRejected: fileDialog.open()
    }
}
