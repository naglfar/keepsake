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

    readonly property bool loading: false  // the window shows its own busy page meanwhile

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
            text: !visible ? "" : "This backup comes from Plasma " + root.plan.archive.plasma
                + "; this system has Plasma " + root.plan.plasma + ". Its settings are brought up to date while restoring"
                + (root.plan.migrations && root.plan.migrations.count > 0
                    ? ": " + root.plan.migrations.count + " updates that Plasma applies to old settings are run again on them."
                    : ".")
        }
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            position: Kirigami.InlineMessage.Position.Header
            visible: root.backupMode && !root.comparing && root.plan.version === "newer"
            type: Kirigami.MessageType.Warning
            text: !visible ? "" : "This backup comes from a newer Plasma (" + root.plan.archive.plasma
                + ") than this system (" + root.plan.plasma + "). Plasma cannot convert settings back, "
                + "so panels and some settings may not come back as saved."
                + (root.plan.major_step ? " Settings of another major version may not work at all." : "")
        }

        Kirigami.InlineMessage {
            Layout.fillWidth: true
            position: Kirigami.InlineMessage.Position.Header
            visible: root.undecided > 0
            type: Kirigami.MessageType.Information
            text: root.undecided === 1
                ? "1 setting needs your decision before restoring; it is marked in the sidebar."
                : root.undecided + " settings need your decision before restoring; they are marked in the sidebar."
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

    Kirigami.LoadingPlaceholder {
        Layout.alignment: Qt.AlignCenter
        Layout.topMargin: Kirigami.Units.gridUnit * 6
        visible: page.loading
        text: root.opening ? "Reading the backup…" : "Reading your settings…"
    }

    // -- this system --------------------------------------------------------------------

    ColumnLayout {
        Layout.fillWidth: true
        visible: !page.loading && !root.backupMode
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
                        let parts = [modelData.id === "favourites" ? modelData.keys + " favourites"
                            : modelData.changed + " changed by you, of " + modelData.keys + " settings"]
                        if (modelData.files > 0) {
                            parts.push(modelData.files + " files, " + modelData.size)
                        }
                        return parts.join(" · ")
                    }
                    icon.name: root.globalDrawer.icons[modelData.id] || "configure"
                    onClicked: root.show(modelData.id)
                }
            }
            FormCard.FormButtonDelegate {
                text: "KDE Store"
                description: root.system ? root.system.store.length + " things installed from the store" : ""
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
                    description: (modelData.installed ? "" : "Not installed; ")
                        + modelData.changed + " changed by you, of " + modelData.keys + " settings"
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
        visible: !page.loading && root.backupMode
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
                visible: root.comparing && (root.plan.base.onlyIn.length + root.plan.base.store.length) > 0
                icon.name: "dialog-information"
                text: "Only in " + (root.comparing ? root.plan.base.file : "")
                description: root.comparing
                    ? root.plan.base.onlyIn.concat(root.plan.base.store.map(s => s + " (KDE Store)")).join(", ")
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
                    description: [changes > 0 ? changes + (changes === 1 ? " setting" : " settings") : "",
                                  files > 0 ? files + (files === 1 ? " file" : " files") : ""]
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
                            parts.push(changes + (changes === 1 ? " setting" : " settings"))
                        }
                        if (files > 0) {
                            parts.push(files + (files === 1 ? " file" : " files"))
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
                ? "The backup comes from an older setup: " + root.plan.migrations.count
                  + " updates that Plasma applies to old settings are run again on the restored ones."
                : ""
        }
        Repeater {
            model: root.plan ? root.plan.notes : []
            delegate: Kirigami.InlineMessage {
                required property string modelData
                Layout.fillWidth: true
                Layout.maximumWidth: Kirigami.Units.gridUnit * 30
                Layout.alignment: Qt.AlignHCenter
                Layout.bottomMargin: Kirigami.Units.smallSpacing
                visible: true
                type: modelData.indexOf("does not exist") >= 0 || modelData.indexOf("log in once") >= 0
                    ? Kirigami.MessageType.Warning : Kirigami.MessageType.Information
                text: modelData
            }
        }
        // Collapsed by hand: FormCard.FormDelegateCollapsible only exists since Kirigami
        // Addons 1.14.
        FormCard.FormCard {
            id: launchers
            property bool expanded: false
            visible: root.plan !== null && root.plan.missing_apps.length > 0

            FormCard.FormButtonDelegate {
                text: root.plan ? root.plan.missing_apps.length + " launchers will not work here" : ""
                description: "Their applications are not installed on this system."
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

        FormCard.FormSectionText {
            visible: root.anythingToRestore
            text: "Restoring replaces your panels and restarts the Plasma shell. Every file it changes is backed up first."
        }
    }
}
