import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import QtQuick.Dialogs
import org.kde.kirigami as Kirigami
import org.kde.kirigamiaddons.formcard as FormCard

// Files and folders of any program that the user has added: on this system, to choose them, or in
// an opened backup, to choose which to restore.
FormCard.FormCardPage {
    id: page

    topPadding: Sizes.pageTop

    title: i18n("Added files")
    actions: root.pageActions

    readonly property var here: root.system && !root.backupMode ? root.system.added : []
    // Without what has been added by now, also with a folder around it.
    readonly property var suggested: root.system && !root.backupMode
        ? root.system.suggested.filter(s => !here.some(a => s.path === a.path || s.path.startsWith(a.path + "/"))) : []
    readonly property var changed: root.plan ? root.plan.added.filter(a => root.addedChanges(a)) : []
    readonly property var same: root.plan ? root.plan.added.filter(a => !root.addedChanges(a)) : []
    readonly property var skipped: root.plan && !root.comparing ? root.plan.added_skipped : []

    function add(locations) {
        if (root.idle()) {
            backend.addFiles(locations)
        }
    }

    function about(file) {
        return [
            file.problem ? i18nc("%1 is a reason", "Missing in a backup: %1", file.problem) : root.files(file.files) + " · " + file.size,
            file.warning,
            file.note,
            file.covered > 0 && !file.problem
                ? i18np("%1 file is left out, as Keepsake saves it anyway or it is a backup.",
                        "%1 files are left out, as Keepsake saves them anyway or they are backups.", file.covered) : "",
            file.unreadable > 0 && !file.problem
                ? i18np("%1 file or folder in it cannot be read.", "%1 files or folders in it cannot be read.", file.unreadable) : ""
        ].filter(s => s).join("\n")
    }

    // What a restore does with it, and what speaks against it.
    function changes(added) {
        const counts = [
            added["new"] > 0 ? i18ncp("files", "%1 new", "%1 new", added["new"]) : "",
            added.changed > 0 ? i18ncp("files", "%1 different", "%1 different", added.changed) : "",
            added.newer_here > 0 ? i18ncp("files", "%1 of them newer here", "%1 of them newer here", added.newer_here) : "",
            added.removed > 0 ? i18ncp("files", "%1 removed", "%1 removed", added.removed) : "",
            added.unchanged > 0 ? i18ncp("files", "%1 unchanged", "%1 unchanged", added.unchanged) : ""
        ].filter(s => s).join(", ")
        if (root.comparing) {
            return counts
        }
        return [
            counts,
            added.warning,
            added.note,
            added.changed > 0 ? i18n("Replaces what is different here.") : "",
            added.old_home > 0
                ? i18np("%1 file names the home folder of the old system, and stays as it is.",
                        "%1 files name the home folder of the old system, and stay as they are.", added.old_home) : ""
        ].filter(s => s).join("\n")
    }

    // -- this system --------------------------------------------------------------------

    CardHeader {
        visible: !root.backupMode
        title: i18n("Files or folders added by you")
    }
    CardText {
        visible: !root.backupMode
        text: i18n("Use this for settings of programs that Keepsake does not know. They are saved as they are, so beware of passwords and the like.")
    }
    Card {
        visible: page.here.length > 0
        Repeater {
            model: page.here
            delegate: FormCard.FormTextDelegate {
                id: entry
                required property var modelData
                icon.name: modelData.folder ? "folder" : "text-x-generic"
                text: modelData.path
                description: page.about(modelData)
                descriptionItem.wrapMode: Text.Wrap
                trailing: QQC2.ToolButton {
                    icon.name: "list-remove"
                    display: QQC2.AbstractButton.IconOnly
                    text: i18nc("%1 is a file or folder", "No longer save %1", entry.modelData.path)
                    QQC2.ToolTip.text: i18n("No longer save it")
                    QQC2.ToolTip.visible: hovered
                    QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                    onClicked: {
                        if (root.idle()) {
                            backend.dropFile(entry.modelData.path)
                        }
                    }
                }

                Tint { type: entry.modelData.problem || entry.modelData.note ? Kirigami.MessageType.Warning : Kirigami.MessageType.Information }
            }
        }
    }
    // Apart from the list, as wide as the card. One below the other if they do not fit.
    Flow {
        visible: !root.backupMode
        Layout.alignment: Qt.AlignHCenter
        Layout.preferredWidth: Sizes.cardWidthIn(page.width, Sizes.cardWidth)
        Layout.topMargin: Kirigami.Units.largeSpacing
        spacing: Kirigami.Units.smallSpacing

        QQC2.Button {
            icon.name: "document-new"
            text: i18n("Add files…")
            enabled: !backend.busy
            onClicked: filesDialog.open()
        }
        QQC2.Button {
            icon.name: "folder-add"
            text: i18n("Add folder…")
            enabled: !backend.busy
            onClicked: folderDialog.open()
        }
    }

    CardHeader {
        visible: page.suggested.length > 0
        title: i18n("Suggestions")
        Layout.topMargin: Kirigami.Units.largeSpacing
    }
    CardText {
        visible: page.suggested.length > 0
        text: i18n("Keepsake does not save these, but they seem to belong to something you have installed.")
    }
    Card {
        visible: page.suggested.length > 0
        Repeater {
            model: page.suggested
            delegate: FormCard.FormTextDelegate {
                id: suggestion
                required property var modelData
                icon.name: modelData.folder ? "folder" : "text-x-generic"
                text: modelData.path
                description: modelData.reason + "\n" + page.about(modelData)
                descriptionItem.wrapMode: Text.Wrap
                trailing: QQC2.ToolButton {
                    icon.name: "list-add"
                    display: QQC2.AbstractButton.IconOnly
                    text: i18nc("%1 is a file or folder", "Save %1 as well", suggestion.modelData.path)
                    enabled: !backend.busy
                    QQC2.ToolTip.text: i18n("Save it as well")
                    QQC2.ToolTip.visible: hovered
                    QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                    onClicked: page.add([suggestion.modelData.path])
                }
            }
        }
    }

    // -- an opened backup ---------------------------------------------------------------

    Kirigami.PlaceholderMessage {
        visible: root.backupMode && page.changed.length + page.same.length + page.skipped.length === 0
        Layout.fillWidth: true
        Layout.topMargin: Kirigami.Units.gridUnit * 2
        icon.name: "document-multiple"
        text: root.comparing ? i18n("No added files in either backup") : i18n("No added files in this backup")
    }

    CardHeader {
        visible: page.changed.length > 0
        title: root.comparing ? i18n("What differs") : i18n("What to restore")
    }
    CardText {
        visible: !root.comparing && page.changed.some(a => a.other_system)
        text: i18n("These come from another system. Settings of programs can contain commands that these then run, so turn on only what you know.")
    }
    Card {
        visible: page.changed.length > 0
        Repeater {
            model: root.comparing ? page.changed : []
            delegate: FormCard.FormTextDelegate {
                required property var modelData
                text: modelData.shown
                description: page.changes(modelData)
            }
        }
        Repeater {
            model: root.comparing ? [] : page.changed
            delegate: FormCard.FormSwitchDelegate {
                id: choice
                required property var modelData
                text: modelData.shown
                description: page.changes(modelData)
                checked: root.isAddedTaken(modelData)
                onToggled: root.setAddedTaken(modelData.shown, checked)

                Tint { type: choice.checked ? Kirigami.MessageType.Information : Kirigami.MessageType.Warning }
            }
        }
    }

    CardHeader {
        visible: page.same.length > 0
        title: root.comparing ? i18n("The same in both backups") : i18n("The same on this system")
    }
    Card {
        visible: page.same.length > 0
        Repeater {
            model: page.same
            delegate: FormCard.FormTextDelegate {
                required property var modelData
                text: modelData.shown
                description: root.files(modelData.unchanged)
            }
        }
    }

    CardHeader {
        visible: page.skipped.length > 0
        title: i18nc("files", "Not restored")
    }
    Card {
        visible: page.skipped.length > 0
        Repeater {
            model: page.skipped.slice(0, 20)
            delegate: FormCard.FormTextDelegate {
                required property var modelData
                text: modelData.path
                description: modelData.reason
            }
        }
        FormCard.FormTextDelegate {
            visible: page.skipped.length > 20
            text: i18np("… and %1 more", "… and %1 more", page.skipped.length - 20)
        }
    }

    FolderDialog {
        id: folderDialog
        title: i18n("Add folder")
        currentFolder: backend.settingsFolder
        onAccepted: page.add([selectedFolder.toString()])
    }

    FileDialog {
        id: filesDialog
        title: i18n("Add files")
        fileMode: FileDialog.OpenFiles
        currentFolder: backend.settingsFolder
        onAccepted: page.add(selectedFiles.map(f => f.toString()))
    }
}
