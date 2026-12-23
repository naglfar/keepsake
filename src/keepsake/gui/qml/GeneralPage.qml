import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import org.kde.kirigamiaddons.formcard as FormCard

// The overview of the current source: this system, or what an opened backup would restore.
FormCard.FormCardPage {
    id: page

    title: root.comparing ? "Compared with " + root.plan.base.file
        : root.backupMode ? "Restore from this backup" : "This system"
    actions: root.pageActions


    header: ColumnLayout {
        spacing: 0
        visible: root.backupMode && (root.undecided > 0 || root.plan.empty
            || (!root.comparing && (root.plan.version === "older" || root.plan.version === "newer")))

        // Which Plasma the backup comes from, when it is not this system's version. An older
        // one is the usual case (moving on from an old release) and is brought up to date; a
        // newer one cannot be.
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            position: Kirigami.InlineMessage.Position.Header
            visible: root.backupMode && !root.comparing && root.plan.version === "older"
            type: Kirigami.MessageType.Information
            text: !visible ? "" : root.plan.version_note
                + (root.plan.migrations && root.plan.migrations.count > 0
                    ? " " + root.count(root.plan.migrations.count, "update") + " that Plasma applies to old settings "
                        + (root.plan.migrations.count === 1 ? "is" : "are") + " run again on them."
                    : "")
        }
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            position: Kirigami.InlineMessage.Position.Header
            visible: root.backupMode && !root.comparing && root.plan.version === "newer"
            type: Kirigami.MessageType.Warning
            text: !visible ? "" : root.plan.version_note
        }

        Kirigami.InlineMessage {
            Layout.fillWidth: true
            position: Kirigami.InlineMessage.Position.Header
            visible: root.undecided > 0
            type: Kirigami.MessageType.Information
            text: root.undecided === 1
                ? "1 setting needs your decision before restoring, as its default has changed. It is marked in the sidebar."
                : root.undecided + " settings need your decision before restoring, as their defaults have changed. "
                    + "They are marked in the sidebar; or decide for all of them here."
            actions: [
                Kirigami.Action {
                    text: root.undecided === 1 ? "As before" : "All as before"
                    tooltip: "Keep the old defaults, so these settings work as on the old system"
                    onTriggered: root.chooseOpen("keep")
                },
                Kirigami.Action {
                    text: root.undecided === 1 ? "New default" : "All new defaults"
                    tooltip: "Take the defaults of this system"
                    onTriggered: root.chooseOpen("adopt")
                }
            ]
        }
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            position: Kirigami.InlineMessage.Position.Header
            visible: root.backupMode && root.plan.empty
            type: Kirigami.MessageType.Positive
            text: root.comparing ? "The two backups do not differ."
                : "This system already matches the backup; there is nothing to restore."
        }
    }

    // -- this system --------------------------------------------------------------------

    ColumnLayout {
        Layout.fillWidth: true
        visible: !root.backupMode
        spacing: 0

        FormCard.FormHeader {
            title: "Last backup"
        }
        FormCard.FormCard {
            FormCard.FormTextDelegate {
                icon.name: "document-save"
                text: backend.lastSave ? backend.lastSave.when : "None yet"
                description: backend.lastSave
                    ? backend.lastSave.path + " (" + backend.lastSave.size + ")"
                    : "Save one to take your settings to a fresh install."
            }
        }

        // The latest restore (or layout change, or undo).
        FormCard.FormHeader {
            visible: !!backend.lastRestore
            title: !!backend.lastRestore && backend.lastRestore.others > 0 ? "Last restores" : "Last restore"
        }
        FormCard.FormCard {
            visible: !!backend.lastRestore

            FormCard.FormTextDelegate {
                readonly property var last: backend.lastRestore
                icon.name: "document-revert"
                // The restore itself, also if the latest run was an undo of it: "Restore of …".
                text: !last ? "" : last.about.charAt(4).toUpperCase() + last.about.slice(5)
                description: !last ? ""
                    : last.empty ? root.nothingToUndo(last)
                    : last.brings_back ? "Undone on " + last.when + "."
                    : "Undoing it puts back " + root.count(last.put_back, "file")
                        + (last.remove > 0 ? " and takes away " + root.count(last.remove, "new one", "new ones") : "")
                        + "."
                trailing: QQC2.Button {
                    visible: !!backend.lastRestore && !backend.lastRestore.empty
                    enabled: !root.blocked
                    icon.name: !!backend.lastRestore && backend.lastRestore.brings_back ? "edit-redo" : "edit-undo"
                    text: !!backend.lastRestore && backend.lastRestore.brings_back ? "Bring it back" : "Undo"
                    onClicked: root.askUndo(backend.lastRestore.folder)
                }
            }
            FormCard.FormButtonDelegate {
                visible: !!backend.lastRestore && backend.lastRestore.others > 0
                icon.name: "view-history"
                text: "All restores…"
                description: "Undo an earlier one, or bring it back"
                enabled: !root.blocked
                onClicked: root.show("restores")
            }
            FormCard.FormButtonDelegate {
                icon.name: "folder-open"
                text: "Open backup folder"
                description: backend.lastRestore ? backend.lastRestore.folder : ""
                onClicked: Qt.openUrlExternally("file://" + backend.lastRestore.folder)
            }
        }

        FormCard.FormHeader {
            title: "What Keepsake looks after"
        }
        FormCard.FormCard {
            Repeater {
                model: root.categories.filter(c => (c.section || "plasma") === "plasma")
                delegate: FormCard.FormButtonDelegate {
                    required property var modelData
                    text: modelData.title
                    description: {
                        let parts = [modelData.favourites ? root.count(modelData.keys, "favourite")
                            : root.settingsSummary(modelData)]
                        if (modelData.files > 0) {
                            parts.push(root.count(modelData.files, "file") + ", " + modelData.size)
                        }
                        return parts.join(" · ")
                    }
                    icon.name: root.globalDrawer.icons[modelData.id] || "configure"
                    onClicked: root.show(modelData.id)
                }
            }
            FormCard.FormButtonDelegate {
                text: "KDE Store"
                description: root.system ? root.count(root.system.store.length, "thing") + " installed from the store" : ""
                icon.name: "get-hot-new-stuff"
                onClicked: root.show("store")
            }
        }

        FormCard.FormHeader {
            visible: root.globalDrawer.apps.length > 0
            title: "Applications"
        }
        FormCard.FormCard {
            visible: root.globalDrawer.apps.length > 0
            Repeater {
                model: root.globalDrawer.apps
                delegate: FormCard.FormButtonDelegate {
                    required property var modelData
                    text: modelData.title
                    description: modelData.installed ? root.settingsSummary(modelData)
                        : modelData.keys === 0 ? "Not installed"
                        : "Not installed; " + root.settingsSummary(modelData)
                    icon.name: root.globalDrawer.icons[modelData.id] || "configure"
                    onClicked: root.show(modelData.id)
                }
            }
        }

        FormCard.FormHeader {
            title: "Desktop"
        }
        FormCard.FormCard {
            FormCard.FormTextDelegate {
                icon.name: "plasma"
                text: root.system ? "Plasma " + root.system.plasma : ""
            }
            FormCard.FormTextDelegate {
                icon.name: "video-display"
                text: "Screens"
                description: root.system ? root.system.screens.join(", ") : ""
            }
            FormCard.FormTextDelegate {
                icon.name: "activities"
                text: "Activities"
                description: root.system ? root.system.activities.join(", ") : ""
            }
        }
    }

    // -- an opened backup ---------------------------------------------------------------

    ColumnLayout {
        Layout.fillWidth: true
        visible: root.backupMode
        spacing: 0

        FormCard.FormHeader {
            title: "Backup"
        }
        FormCard.FormCard {
            FormCard.FormTextDelegate {
                icon.name: "document-open-recent"
                text: root.plan ? "Saved " + root.plan.archive.created.replace("T", " ").slice(0, 16) : ""
                description: !root.plan ? ""
                    : root.comparing
                    ? "With Plasma " + root.plan.archive.plasma + "; " + root.plan.base.file + " has Plasma "
                        + root.plan.base.plasma + ", saved " + root.plan.base.created.replace("T", " ").slice(0, 16)
                    : "With Plasma " + root.plan.archive.plasma + "; this system has Plasma " + root.plan.plasma
            }
            FormCard.FormTextDelegate {
                visible: root.comparing
                icon.name: "document-compare"
                text: "Changes read from " + (root.comparing ? root.plan.base.file : "") + " to this backup"
                description: "Restoring is off while comparing; stop comparing to restore this backup here."
            }
            FormCard.FormTextDelegate {
                visible: root.comparing && (root.plan.base.titles.length + root.plan.base.store.length) > 0
                icon.name: "dialog-information"
                text: "Only in " + (root.comparing ? root.plan.base.file : "")
                description: root.comparing
                    ? root.plan.base.titles.concat(root.plan.base.store.map(s => s.name + " (KDE Store)")).join(", ")
                    : ""
            }
        }

        FormCard.FormHeader {
            title: root.comparing ? "What differs" : "What to restore"
        }
        FormCard.FormCard {
            // Comparing: each category leads to its differences.
            Repeater {
                model: root.comparing
                    ? root.categories.filter(c => root.changeCount(c.id) + root.fileCount(c.id) > 0) : []
                delegate: FormCard.FormButtonDelegate {
                    required property var modelData
                    readonly property int changes: root.changeCount(modelData.id)
                    readonly property int files: root.fileCount(modelData.id)
                    text: modelData.title
                    description: [changes > 0 ? root.count(changes, "setting") : "",
                                  files > 0 ? root.count(files, "file") : ""]
                        .filter(s => s).join(", ")
                    onClicked: root.show(modelData.id)
                }
            }
            Repeater {
                model: root.comparing ? [] : root.categories.filter(c => (c.section || "plasma") === "plasma" || root.changeCount(c.id) + root.fileCount(c.id) > 0)
                delegate: FormCard.FormSwitchDelegate {
                    required property var modelData
                    readonly property int changes: root.changeCount(modelData.id)
                    readonly property int files: root.fileCount(modelData.id)
                    readonly property int open: root.decisionsIn(modelData.id)
                    text: modelData.title
                    description: {
                        if (changes + files === 0) {
                            return "Nothing changes"
                        }
                        let parts = []
                        if (changes > 0) {
                            parts.push(root.count(changes, "setting"))
                        }
                        if (files > 0) {
                            parts.push(root.count(files, "file"))
                        }
                        let text = parts.join(", ")
                        if (open > 0) {
                            text += "; " + open + " to decide"
                        }
                        return text
                    }
                    enabled: changes + files > 0
                    checked: changes + files > 0 && root.isRestored(modelData.id)
                    onToggled: root.setRestored(modelData.id, checked)
                }
            }
            FormCard.FormButtonDelegate {
                readonly property var plan: root.plan
                readonly property int bundled: plan ? plan.store.filter(e => e.status === "bundled").length : 0
                readonly property int missing: plan ? plan.store.filter(e => e.status === "missing").length : 0
                visible: bundled + missing > 0
                text: "KDE Store"
                description: (bundled ? bundled + " can be installed from the backup" : "")
                    + (bundled && missing ? ", " : "")
                    + (missing ? missing + " from the store" : "")
                icon.name: "get-hot-new-stuff"
                onClicked: root.show("store")
            }
        }

        FormCard.FormHeader {
            visible: root.plan !== null && (root.plan.notes.length > 0 || root.plan.missing_apps.length > 0
                || root.missingDesigns.length > 0
                || (root.plan.version !== "older" && !!root.plan.migrations && root.plan.migrations.count > 0))
            title: "Good to know"
        }
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            Layout.maximumWidth: Kirigami.Units.gridUnit * 30
            Layout.alignment: Qt.AlignHCenter
            Layout.bottomMargin: Kirigami.Units.smallSpacing
            // An older Plasma says so at the top; this is for updates of applications.
            visible: !!(root.plan && root.plan.version !== "older" && root.plan.migrations && root.plan.migrations.count > 0)
            type: Kirigami.MessageType.Information
            text: visible
                ? "The backup comes from an older setup: " + root.count(root.plan.migrations.count, "update")
                  + " that Plasma applies to old settings " + (root.plan.migrations.count === 1 ? "is" : "are")
                  + " run again on the restored ones."
                : ""
        }
        Repeater {
            model: root.plan ? root.plan.notes : []
            delegate: Kirigami.InlineMessage {
                required property var modelData
                Layout.fillWidth: true
                Layout.maximumWidth: Kirigami.Units.gridUnit * 30
                Layout.alignment: Qt.AlignHCenter
                Layout.bottomMargin: Kirigami.Units.smallSpacing
                visible: true
                type: modelData.warning ? Kirigami.MessageType.Warning : Kirigami.MessageType.Information
                text: modelData.text
            }
        }
        // Collapsed by hand: FormCard.FormDelegateCollapsible only exists since Kirigami
        // Addons 1.14.
        FormCard.FormCard {
            id: launchers
            property bool expanded: false
            visible: root.plan !== null && root.plan.missing_apps.length > 0

            FormCard.FormButtonDelegate {
                text: root.plan ? root.count(root.plan.missing_apps.length, "launcher") + " will not work here" : ""
                description: root.plan && root.plan.missing_apps.length === 1
                    ? "Its application is not installed on this system."
                    : "Their applications are not installed on this system."
                onClicked: launchers.expanded = !launchers.expanded
            }
            Repeater {
                model: launchers.expanded && root.plan ? root.plan.missing_apps : []
                delegate: FormCard.FormTextDelegate {
                    required property var modelData
                    text: modelData.app
                    description: modelData.reason + "\nUsed in: " + modelData.places.join(", ")
                }
            }
        }

        FormCard.FormCard {
            id: designs
            property bool expanded: false
            visible: root.missingDesigns.length > 0

            FormCard.FormButtonDelegate {
                text: root.missingDesigns.length === 1
                    ? "1 design is missing on this system"
                    : "%1 designs are missing on this system".arg(root.missingDesigns.length)
                description: "Your settings use themes this system does not have. Best install them before restoring, from your distribution's packages or the KDE Store."
                onClicked: designs.expanded = !designs.expanded
            }
            Repeater {
                model: designs.expanded ? root.missingDesigns : []
                delegate: FormCard.FormTextDelegate {
                    required property var modelData
                    text: "%1: %2".arg(modelData.kind).arg(modelData.name)
                    description: modelData.effect + "\nUsed by: " + modelData.used_by.join(", ")
                        + (modelData.store ? "\nPart of the KDE Store entry “%1” of this backup".arg(modelData.store) : "")
                }
            }
        }

        FormCard.FormSectionText {
            visible: root.anythingToRestore
            text: "Restoring replaces your panels and restarts the Plasma shell. Every file it changes is backed up first."
        }
    }
}
