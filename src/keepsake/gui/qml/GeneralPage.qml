import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import org.kde.kirigamiaddons.formcard as FormCard

// The overview of the current source: this system, or what an opened backup would restore.
FormCard.FormCardPage {
    id: page

    title: root.comparing ? i18nc("%1 is a file name", "Compared with %1", root.plan.base.file)
        : root.backupMode ? i18n("Restore from this backup") : i18n("This system")
    actions: root.pageActions

    // How wide a column is when there are two: a card at its full width (30) and a little more,
    // as a card only gets its round corners when it has space around it.
    readonly property real columnWidth: Kirigami.Units.gridUnit * 31
    // Two columns next to each other fit.
    readonly property bool wide: width >= columnWidth * 2 + Kirigami.Units.gridUnit * 2

    function version(plasma) {
        return plasma || i18nc("a version is", "unknown")
    }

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
                    ? " " + i18np("%1 update that Plasma applies to old settings is run again on them.",
                                  "%1 updates that Plasma applies to old settings are run again on them.",
                                  root.plan.migrations.count)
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
            text: i18np("%1 setting needs your decision before restoring, as its default is different on this system. It is marked in the sidebar.",
                        "%1 settings need your decision before restoring, as their defaults are different on this system. They are marked in the sidebar; or decide for all of them here.",
                        root.undecided)
            actions: [
                Kirigami.Action {
                    text: root.undecided === 1 ? i18n("As in the backup") : i18n("All as in the backup")
                    tooltip: i18n("Keep the defaults of the system the backup was made on, so these settings work as they did there")
                    onTriggered: root.chooseOpen("keep")
                },
                Kirigami.Action {
                    text: root.undecided === 1 ? i18n("This system's default") : i18n("All to this system's defaults")
                    tooltip: i18n("Take the defaults of this system")
                    onTriggered: root.chooseOpen("adopt")
                }
            ]
        }
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            position: Kirigami.InlineMessage.Position.Header
            visible: root.backupMode && root.plan.empty
            type: Kirigami.MessageType.Positive
            text: root.comparing ? i18n("The two backups do not differ.")
                : i18n("This system already matches the backup; there is nothing to restore.")
        }
    }

    // -- this system --------------------------------------------------------------------

    // In a wide window the second half moves next to the first one.
    GridLayout {
        Layout.fillWidth: !page.wide
        Layout.alignment: Qt.AlignHCenter
        visible: !root.backupMode
        columns: page.wide ? 2 : 1
        columnSpacing: 0
        rowSpacing: 0

        ColumnLayout {
            Layout.fillWidth: true
            Layout.maximumWidth: page.wide ? page.columnWidth : Infinity
            Layout.preferredWidth: page.columnWidth
            Layout.alignment: Qt.AlignTop
            spacing: 0

            FormCard.FormHeader {
                title: i18n("Last backup")
            }
            FormCard.FormCard {
                FormCard.FormTextDelegate {
                    icon.name: "document-save"
                    text: backend.lastSave ? backend.lastSave.when : i18nc("a backup", "None yet")
                    description: backend.lastSave
                        ? backend.lastSave.path + " (" + backend.lastSave.size + ")"
                        : i18n("Save one to take your settings to a fresh install.")
                }
            }

            // The latest restore (or layout change, or undo).
            FormCard.FormHeader {
                visible: !!backend.lastRestore
                title: !!backend.lastRestore && backend.lastRestore.others > 0 ? i18n("Last restores") : i18n("Last restore")
            }
            FormCard.FormCard {
                visible: !!backend.lastRestore

                FormCard.FormButtonDelegate {
                    readonly property var last: backend.lastRestore
                    icon.name: "document-revert"
                    // The restore itself, also if the latest run was an undo of it.
                    text: last ? last.title : ""
                    description: !last ? ""
                        : last.empty ? root.nothingToUndo(last)
                        : last.brings_back ? i18nc("%1 is a date and time", "Undone on %1.", last.when)
                        : last.put_back === 0 && last.remove > 0
                        ? i18np("Undoing it takes away %1 new file or folder.", "Undoing it takes away %1 new files or folders.", last.remove)
                        : [i18np("Undoing it puts back %1 file.", "Undoing it puts back %1 files.", last.put_back),
                           last.remove > 0 ? i18np("It takes away %1 new one.", "It takes away %1 new ones.", last.remove) : ""]
                            .filter(s => s).join(" ")
                    enabled: !root.blocked
                    // The arrow of the other rows, with a word before it that says what a
                    // click does here.
                    trailingLogo.visible: false
                    trailing: RowLayout {
                        visible: !!backend.lastRestore && !backend.lastRestore.empty
                        spacing: Kirigami.Units.largeSpacing
                        QQC2.Label {
                            text: !!backend.lastRestore && backend.lastRestore.brings_back ? i18n("Bring it back") : i18nc("a button", "Undo")
                        }
                        FormCard.FormArrow {}
                    }
                    onClicked: root.askUndo(last.folder)
                }
                FormCard.FormButtonDelegate {
                    visible: !!backend.lastRestore && backend.lastRestore.others > 0
                    icon.name: "view-history"
                    text: i18n("All restores…")
                    description: i18n("Undo an earlier one, or bring it back")
                    enabled: !root.blocked
                    onClicked: root.show("restores")
                }
                FormCard.FormButtonDelegate {
                    icon.name: "folder-open"
                    text: i18n("Open backup folder")
                    description: backend.lastRestore ? backend.lastRestore.folder : ""
                    onClicked: Qt.openUrlExternally("file://" + backend.lastRestore.folder)
                }
            }

            FormCard.FormHeader {
                title: i18n("Plasma settings")
            }
            FormCard.FormCard {
                Repeater {
                    model: root.categories.filter(c => (c.section || "plasma") === "plasma")
                    delegate: FormCard.FormButtonDelegate {
                        required property var modelData
                        text: modelData.title
                        description: {
                            let parts = [modelData.favorites ? root.favorites(modelData.keys)
                                : root.settingsSummary(modelData)]
                            if (modelData.files > 0) {
                                parts.push(root.files(modelData.files) + ", " + modelData.size)
                            }
                            return parts.join(" · ")
                        }
                        icon.name: root.globalDrawer.icons[modelData.id] || "configure"
                        onClicked: root.show(modelData.id)
                    }
                }
                FormCard.FormButtonDelegate {
                    text: i18n("KDE Store")
                    description: root.system ? i18np("%1 thing installed from the store", "%1 things installed from the store", root.system.store.length) : ""
                    icon.name: "get-hot-new-stuff"
                    onClicked: root.show("store")
                }
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.maximumWidth: page.wide ? page.columnWidth : Infinity
            Layout.preferredWidth: page.columnWidth
            Layout.alignment: Qt.AlignTop
            spacing: 0

            FormCard.FormHeader {
                visible: root.globalDrawer.apps.length > 0
                title: i18n("Applications")
            }
            FormCard.FormCard {
                visible: root.globalDrawer.apps.length > 0
                Repeater {
                    model: root.globalDrawer.apps
                    delegate: FormCard.FormButtonDelegate {
                        required property var modelData
                        text: modelData.title
                        description: modelData.installed ? root.settingsSummary(modelData)
                            : [i18nc("an application is", "Not installed"),
                               modelData.keys > 0 ? root.settingsSummary(modelData) : ""].filter(s => s).join(" · ")
                        icon.name: root.globalDrawer.icons[modelData.id] || "configure"
                        onClicked: root.show(modelData.id)
                    }
                }
            }

            FormCard.FormHeader {
                title: i18nc("the Plasma desktop", "Desktop")
            }
            FormCard.FormCard {
                FormCard.FormTextDelegate {
                    icon.name: "plasma"
                    text: root.system ? "Plasma " + root.system.plasma : ""
                }
                FormCard.FormTextDelegate {
                    icon.name: "video-display"
                    text: i18n("Screens")
                    description: root.system ? root.system.screens.join(", ") : ""
                }
                FormCard.FormTextDelegate {
                    icon.name: "activities"
                    text: i18n("Activities")
                    description: root.system ? root.system.activities.join(", ") : ""
                }
            }
        }
    }

    // -- an opened backup ---------------------------------------------------------------

    ColumnLayout {
        Layout.fillWidth: true
        visible: root.backupMode
        spacing: 0

        FormCard.FormHeader {
            title: i18nc("a file with saved settings", "Backup")
        }
        FormCard.FormCard {
            FormCard.FormTextDelegate {
                icon.name: "document-open-recent"
                text: root.plan ? i18nc("%1 is a date and time", "Saved %1", root.plan.archive.when) : ""
                description: !root.plan ? ""
                    : root.comparing
                    ? i18nc("%1 and %3 are versions, %2 a file name, %4 a date and time",
                            "With Plasma %1; %2 has Plasma %3, saved %4", page.version(root.plan.archive.plasma),
                            root.plan.base.file, page.version(root.plan.base.plasma), root.plan.base.when)
                    : i18n("With Plasma %1; this system has Plasma %2", page.version(root.plan.archive.plasma),
                           page.version(root.plan.plasma))
            }
            FormCard.FormTextDelegate {
                visible: root.comparing
                icon.name: "document-compare"
                text: root.comparing ? i18nc("%1 is a file name", "Changes read from %1 to this backup", root.plan.base.file) : ""
                description: i18n("Restoring is off while comparing; stop comparing to restore this backup here.")
            }
            FormCard.FormTextDelegate {
                visible: root.comparing && (root.plan.base.titles.length + root.plan.base.store.length) > 0
                icon.name: "dialog-information"
                text: root.comparing ? i18nc("%1 is a file name", "Only in %1", root.plan.base.file) : ""
                description: root.comparing
                    ? root.plan.base.titles.concat(root.plan.base.store.map(s => i18nc("%1 is a name", "%1 (KDE Store)", s.name))).join(", ")
                    : ""
            }
        }

        FormCard.FormHeader {
            title: root.comparing ? i18n("What differs") : i18n("What to restore")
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
                    description: [changes > 0 ? root.settings(changes) : "",
                                  files > 0 ? root.files(files) : ""]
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
                            return i18n("Nothing changes")
                        }
                        let parts = []
                        if (changes > 0) {
                            parts.push(root.settings(changes))
                        }
                        if (files > 0) {
                            parts.push(root.files(files))
                        }
                        if (open > 0) {
                            parts.push(i18ncp("settings", "%1 to decide", "%1 to decide", open))
                        }
                        return [parts.join(", "), root.leftOutText(modelData.id)].filter(s => s).join("\n")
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
                text: i18n("KDE Store")
                description: [
                    bundled ? i18ncp("things", "%1 can be installed from the backup", "%1 can be installed from the backup", bundled) : "",
                    missing ? i18ncp("things to install", "%1 from the store", "%1 from the store", missing) : ""
                ].filter(s => s).join(", ")
                icon.name: "get-hot-new-stuff"
                onClicked: root.show("store")
            }
        }

        FormCard.FormHeader {
            visible: root.plan !== null && (root.notes.length > 0 || root.missingApps.length > 0
                || root.missingDesigns.length > 0
                || (root.plan.version !== "older" && !!root.plan.migrations && root.plan.migrations.count > 0))
            title: i18n("Good to know")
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
                ? i18np("The backup comes from an older setup: %1 update that Plasma applies to old settings is run again on the restored ones.",
                        "The backup comes from an older setup: %1 updates that Plasma applies to old settings are run again on the restored ones.",
                        root.plan.migrations.count)
                : ""
        }
        Repeater {
            model: root.notes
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
            visible: root.missingApps.length > 0

            FormCard.FormButtonDelegate {
                text: root.plan ? i18np("%1 launcher will not work here", "%1 launchers will not work here", root.missingApps.length) : ""
                description: root.missingApps.length === 1
                    ? i18n("Its application is not installed on this system.")
                    : i18n("Their applications are not installed on this system.")
                onClicked: launchers.expanded = !launchers.expanded
            }
            Repeater {
                model: launchers.expanded ? root.missingApps : []
                delegate: FormCard.FormTextDelegate {
                    required property var modelData
                    text: modelData.app
                    description: modelData.reason + "\n" + i18nc("%1 lists panels and the like", "Used in: %1", modelData.places.join(", "))
                }
            }
        }

        FormCard.FormCard {
            id: designs
            property bool expanded: false
            visible: root.missingDesigns.length > 0

            FormCard.FormButtonDelegate {
                text: i18np("%1 design is missing on this system", "%1 designs are missing on this system",
                            root.missingDesigns.length)
                description: i18n("Your settings use themes this system does not have. Best install them before restoring, from your distribution's packages or the KDE Store.")
                onClicked: designs.expanded = !designs.expanded
            }
            Repeater {
                model: designs.expanded ? root.missingDesigns : []
                delegate: FormCard.FormTextDelegate {
                    required property var modelData
                    text: i18nc("a kind of thing and its name, such as Icon theme: Papirus", "%1: %2", modelData.kind, modelData.name)
                    description: [
                        modelData.effect,
                        i18nc("%1 lists what uses a design", "Used by: %1", modelData.used_by.join(", ")),
                        modelData.store ? i18n("Part of the KDE Store entry “%1” of this backup", modelData.store) : ""
                    ].filter(s => s).join("\n")
                }
            }
        }

        FormCard.FormSectionText {
            visible: root.anythingToRestore && !root.comparing
            text: root.layoutRestored
                ? i18n("Restoring replaces your panels and restarts the Plasma shell. Every file it changes is backed up first.")
                : i18n("Restoring restarts the Plasma shell. Every file it changes is backed up first.")
        }
    }
}
