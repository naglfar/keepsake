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

    // Which of these are turned off.
    property var leaveOut: []
    readonly property var sorts: [
        { id: "fonts", title: i18n("Your own fonts") },
        { id: "scripts", title: i18n("Scripts and programs") },
        { id: "wallpapers", title: i18n("Wallpapers") },
        { id: "sounds", title: i18n("Sounds") },
        { id: "added", title: i18n("Added files") }
    ].filter(sort => filesOf(sort.id).length > 0)

    // What the chosen categories have of a sort of files. What the user has added belongs to none.
    function filesOf(sort) {
        if (sort === "added") {
            return root.system ? root.system.added.filter(f => !f.problem) : []
        }
        return root.system
            ? root.system.home_files.filter(f => f.sort === sort && f.categories.some(c => chosen.indexOf(c) >= 0)) : []
    }

    function aboutFiles(sort) {
        const files = filesOf(sort)
        const names = sort === "fonts" && root.system.fonts.length > 0 ? root.system.fonts : files.map(f => f.path)
        const size = backend.sizeText(files.reduce((sum, f) => sum + f.bytes, 0)).replace(" ", "\u00a0")
        const text = i18nc("%1 are names of files or fonts, %2 their size", "%1 (%2)", namesOf(names), size)
        if (sort === "added" && files.some(f => f.warning)) {
            return text + "\n" + files.map(f => f.warning).filter((w, i, all) => w && all.indexOf(w) === i).join("\n")
        }
        return sort === "scripts" ? text + "\n" + i18n("If a script needs other files, those are not included.") : text
    }

    function without(list, id) {
        return list.filter(x => x !== id)
    }

    function namesOf(files) {
        const names = files.slice(0, 3).join(", ")
        return files.length > 3 ? i18nc("%1 are file names, %2 a number", "%1 and %2 more", names, files.length - 3) : names
    }

    // Themes from the distribution's packages are only named in a backup.
    readonly property var outside: root.system
        ? chosen.reduce((all, id) => all.concat(root.system.designs_outside[id] || []), [])
            .filter((name, i, all) => all.indexOf(name) === i) : []

    // Always begins with everything, so that nothing is missing unnoticed.
    onAboutToShow: {
        chosen = listed.map(c => c.id)
        leaveOut = []
        bundle.checked = false
        categories.expanded = false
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

        FormCard.FormButtonDelegate {
            id: categories
            property bool expanded: false
            Layout.fillWidth: true
            horizontalPadding: Sizes.dialogPadding
            text: i18n("Categories")
            description: dialog.chosen.length === dialog.listed.length
                ? i18nc("categories", "All selected")
                : dialog.chosen.length === 0
                ? i18nc("categories", "0 of %1 selected, choose at least one", dialog.listed.length)
                : i18nc("categories", "%1 of %2 selected", dialog.chosen.length, dialog.listed.length)
            trailingLogo.visible: false
            trailing: RowLayout {
                spacing: Kirigami.Units.largeSpacing
                QQC2.Label {
                    text: i18nc("a button that shows a list", "Choose")
                    color: Kirigami.Theme.disabledTextColor
                }
                FormCard.FormArrow {
                    direction: categories.expanded ? Qt.UpArrow : Qt.DownArrow
                }
            }
            onClicked: expanded = !expanded
        }
        // Not a FormCheckDelegate: with three states, a click only changes its own mark.
        QQC2.CheckBox {
            readonly property bool all: dialog.chosen.length === dialog.listed.length
            Layout.fillWidth: true
            visible: categories.expanded
            leftPadding: Sizes.dialogPadding
            rightPadding: Sizes.dialogPadding
            topPadding: Kirigami.Units.smallSpacing
            bottomPadding: Kirigami.Units.smallSpacing
            text: i18n("Select all")
            tristate: true
            checkState: all ? Qt.Checked : dialog.chosen.length > 0 ? Qt.PartiallyChecked : Qt.Unchecked
            nextCheckState: () => checkState  // what is chosen decides, not the click
            onClicked: dialog.chosen = all ? [] : dialog.listed.map(c => c.id)
        }
        Repeater {
            model: categories.expanded ? dialog.listed : []
            delegate: FormCard.FormCheckDelegate {
                id: category
                required property var modelData
                Layout.fillWidth: true
                horizontalPadding: Sizes.dialogPadding
                leftPadding: Sizes.dialogPadding + Kirigami.Units.gridUnit
                verticalPadding: Kirigami.Units.smallSpacing
                text: modelData.title
                trailing: QQC2.Label {
                    Layout.maximumWidth: category.width * 0.55
                    text: root.summary(category.modelData.id)
                    color: Kirigami.Theme.disabledTextColor
                    elide: Text.ElideRight
                }
                checked: dialog.chosen.indexOf(modelData.id) >= 0
                onToggled: dialog.chosen = dialog.without(dialog.chosen, modelData.id).concat(checked ? [modelData.id] : [])
            }
        }

        FormCard.FormDelegateSeparator {
            Layout.topMargin: categories.expanded ? Kirigami.Units.largeSpacing : 0
        }

        Kirigami.Heading {
            Layout.fillWidth: true
            Layout.topMargin: Kirigami.Units.gridUnit
            leftPadding: Sizes.dialogPadding
            rightPadding: Sizes.dialogPadding
            visible: dialog.sorts.length > 0 || bundle.visible
            level: 4
            text: i18n("Include files")
        }
        Repeater {
            model: dialog.sorts
            delegate: FormCard.FormSwitchDelegate {
                required property var modelData
                Layout.fillWidth: true
                horizontalPadding: Sizes.dialogPadding
                text: modelData.title
                description: dialog.aboutFiles(modelData.id)
                checked: dialog.leaveOut.indexOf(modelData.id) < 0
                onToggled: dialog.leaveOut = dialog.without(dialog.leaveOut, modelData.id).concat(checked ? [] : [modelData.id])
            }
        }
        FormCard.FormSwitchDelegate {
            id: bundle
            Layout.fillWidth: true
            horizontalPadding: Sizes.dialogPadding
            visible: !!root.system && root.system.store.length > 0
            text: i18n("Files from the KDE Store")
            description: visible ? dialog.namesOf(root.system.store.map(s => s.name)) + "\n"
                + i18n("This way, they can be installed during the restore. Increases backup size.") : ""
        }

        QQC2.Label {
            Layout.fillWidth: true
            leftPadding: Sizes.dialogPadding
            rightPadding: Sizes.dialogPadding
            topPadding: Kirigami.Units.largeSpacing
            bottomPadding: Kirigami.Units.largeSpacing
            visible: dialog.outside.length > 0
            text: i18n("Not included: %1. Install them on the new system before restoring.", dialog.outside.join(", "))
            wrapMode: Text.Wrap
            color: Kirigami.Theme.disabledTextColor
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
        root.save(file, chosen.concat(unlisted), bundle.checked, leaveOut)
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
