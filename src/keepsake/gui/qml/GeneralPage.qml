import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import org.kde.kirigamiaddons.formcard as FormCard

// The overview of the current source: this system, or what an opened backup would restore.
FormCard.FormCardPage {
    id: page

    topPadding: Sizes.pageTop

    title: root.comparing ? i18nc("%1 is a file name", "Compared with %1", root.plan.base.file)
        : root.backupMode ? i18n("Restore from this backup") : i18n("This system")
    actions: root.pageActions

    // What a backup of this system leaves out because it may not be read.
    readonly property var unreadable: !root.backupMode && root.system ? root.system.unreadable : []

    // What the user has added and is not there any more, or cannot be read.
    readonly property var addedMissing: !root.backupMode && root.system ? root.system.added.filter(a => a.problem) : []

    // Two columns next to each other fit.
    readonly property bool wide: width >= Sizes.columnWidth * 2 + Kirigami.Units.gridUnit * 2

    function version(plasma) {
        return plasma || i18nc("a version is", "unknown")
    }

    function screens(rows) {
        return rows.map(s => s.about ? i18nc("a screen and how it is set up", "%1: %2", s.name, s.about) : s.name).join("\n")
    }

    // When a backup was made, and that it was elsewhere: some settings then stay as they are.
    function saved(archive) {
        if (!root.comparing && archive.system === "another") {
            return i18nc("%1 is a date and time", "Saved %1 on another system", archive.when)
        }
        if (!root.comparing && archive.system === "unknown") {
            return i18nc("%1 is a date and time", "Saved %1 on an unknown system", archive.when)
        }
        return i18nc("%1 is a date and time", "Saved %1", archive.when)
    }

    header: ColumnLayout {
        spacing: 0
        visible: page.unreadable.length + page.addedMissing.length > 0 || root.backupMode && (root.undecided > 0 || root.plan.empty
            || (!root.comparing && (root.plan.version === "older" || root.plan.version === "newer")))

        Kirigami.InlineMessage {
            Layout.fillWidth: true
            position: Kirigami.InlineMessage.Position.Header
            visible: page.unreadable.length > 0
            type: Kirigami.MessageType.Warning
            // The first ones: a folder copied as root may have thousands.
            text: i18np("%1 file or folder cannot be read and will be missing in a backup:",
                        "%1 files or folders cannot be read and will be missing in a backup:", page.unreadable.length)
                + "\n" + page.unreadable.slice(0, 3).concat(page.unreadable.length > 3 ? ["…"] : []).join("\n")
        }

        Kirigami.InlineMessage {
            Layout.fillWidth: true
            position: Kirigami.InlineMessage.Position.Header
            visible: page.addedMissing.length > 0
            type: Kirigami.MessageType.Warning
            text: i18np("%1 file or folder you have added does not exist anymore:",
                        "%1 files or folders you have added don not exist anymore:", page.addedMissing.length)
                + "\n" + page.addedMissing.slice(0, 3).map(a => i18nc("a file and a reason", "%1: %2", a.path, a.problem))
                    .concat(page.addedMissing.length > 3 ? ["…"] : []).join("\n")
            actions: Kirigami.Action {
                text: i18nc("a button", "Show")
                onTriggered: root.show("added")
            }
        }

        // Which Plasma the backup comes from, when it is not this system's version. An older
        // one is the usual case (moving on from an old release) and is brought up to date; a
        // newer one cannot be.
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            position: Kirigami.InlineMessage.Position.Header
            visible: root.backupMode && !root.comparing && root.plan.version === "older"
            type: Kirigami.MessageType.Information
            text: !visible ? "" : root.plan.version_note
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
            // In the color of the marks in the sidebar, but it is a question and no error.
            type: Kirigami.MessageType.Error
            icon.name: "emblem-question"  // from the same set as the other messages have
            text: i18np("%1 setting has a different default here than in the backup. Which one should apply?",
                        "%1 settings have different defaults here than in the backup. Which ones should apply? You can also decide one by one in the marked categories.",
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
            // Not visible if a file here could not be compared: "Good to know" names it.
            visible: root.backupMode && root.plan.empty && !root.notes.some(n => n.about === "unreadable" || n.about === "absent" || n.about === "folder")
            type: Kirigami.MessageType.Positive
            text: root.comparing ? i18n("The two backups do not differ.")
                : i18n("This system already matches the backup. There is nothing to restore.")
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
            Layout.maximumWidth: page.wide ? Sizes.columnWidth : Infinity
            Layout.preferredWidth: Sizes.columnWidth
            Layout.alignment: Qt.AlignTop
            spacing: 0

            CardHeader {
                title: i18n("Your last backup")
            }
            Card {
                FormCard.FormTextDelegate {
                    icon.name: "document-save"
                    text: backend.lastSave ? backend.lastSave.when : i18nc("a backup", "None yet")
                    description: backend.lastSave
                        ? backend.lastSave.path + " (" + backend.lastSave.size + ")"
                        : i18n("Save one to take your settings to a fresh install.")
                }
            }

            // The latest restore (or layout change, or undo).
            CardHeader {
                title: i18n("Recent changes")
            }
            Card {
                // Before the first one: that a restore is safe to try.
                FormCard.FormTextDelegate {
                    visible: !backend.lastRestore
                    icon.name: "document-revert"
                    text: i18n("No restores yet")
                    description: i18n("An automatic backup is created before every restore.")
                }
                FormCard.FormButtonDelegate {
                    readonly property var last: backend.lastRestore
                    visible: !!last
                    icon.name: "document-revert"
                    // The restore itself, also if the latest run was an undo of it.
                    text: last ? last.title : ""
                    description: !last ? ""
                        : last.empty ? root.nothingToUndo(last)
                        : last.brings_back ? i18nc("%1 is a date and time", "Undone on %1.", last.when)
                        : last.put_back === 0 && last.remove > 0
                        ? i18np("Undoing it removes %1 new file or folder.", "Undoing it removes %1 new files or folders.", last.remove)
                        : [i18np("Undoing it restores %1 file.", "Undoing it restores %1 files.", last.put_back),
                           last.remove > 0 ? i18np("It removes %1 new one.", "It removes %1 new ones.", last.remove) : ""]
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
                    text: i18n("Automatic backups")
                    description: i18n("Made before every change")
                    enabled: !root.blocked
                    onClicked: root.show("restores")
                }
                ExternalRow {
                    icon.name: "folder-open"
                    text: i18n("Open automatic backups folder")
                    description: backend.backupsFolder
                    onClicked: backend.openBackups()
                }
            }

            CardHeader {
                title: i18n("Plasma settings")
            }
            Card {
                Repeater {
                    model: root.categories.filter(c => (c.section || "plasma") === "plasma")
                    delegate: FormCard.FormButtonDelegate {
                        required property var modelData
                        text: modelData.title
                        description: root.summary(modelData.id)
                        icon.name: root.globalDrawer.icons[modelData.id] || "configure"
                        onClicked: root.show(modelData.id)
                    }
                }
                FormCard.FormButtonDelegate {
                    text: i18n("KDE Store")
                    description: !root.system ? ""
                        : root.system.store.length === 0 ? i18n("Nothing installed from the KDE Store")
                        : i18np("%1 thing installed from the KDE Store", "%1 things installed from the KDE Store", root.system.store.length)
                    icon.name: "get-hot-new-stuff"
                    onClicked: root.show("store")
                }
                FormCard.FormButtonDelegate {
                    text: i18n("Added files")
                    description: root.addedSummary
                    icon.name: "document-multiple"
                    onClicked: root.show("added")
                }
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.maximumWidth: page.wide ? Sizes.columnWidth : Infinity
            Layout.preferredWidth: Sizes.columnWidth
            Layout.alignment: Qt.AlignTop
            spacing: 0

            CardHeader {
                visible: root.globalDrawer.apps.length > 0
                title: i18n("Applications")
            }
            Card {
                visible: root.globalDrawer.apps.length > 0
                Repeater {
                    model: root.globalDrawer.apps
                    delegate: FormCard.FormButtonDelegate {
                        required property var modelData
                        text: modelData.title
                        description: modelData.installed ? root.summary(modelData.id)
                            : [i18nc("an application is", "Not installed"),
                               modelData.keys > 0 ? root.summary(modelData.id) : ""].filter(s => s).join(" · ")
                        icon.name: root.globalDrawer.icons[modelData.id] || "configure"
                        onClicked: root.show(modelData.id)
                    }
                }
            }

            CardHeader {
                title: i18nc("the Plasma desktop", "Desktop")
            }
            Card {
                FormCard.FormTextDelegate {
                    icon.name: "plasma"
                    text: root.system ? "Plasma " + root.system.plasma : ""
                }
                FormCard.FormTextDelegate {
                    icon.name: "video-display"
                    text: i18n("Screens")
                    description: page.screens(root.system ? root.system.screens : [])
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

        CardHeader {
            title: i18nc("a file with saved settings", "Backup")
        }
        Card {
            FormCard.FormTextDelegate {
                icon.name: "document-open-recent"
                text: root.plan ? page.saved(root.plan.archive) : ""
                description: !root.plan ? ""
                    : root.comparing
                    ? i18nc("%1 and %3 are versions, %2 a file name, %4 a date and time",
                            "With Plasma %1 (%2: Plasma %3, saved %4)", page.version(root.plan.archive.plasma),
                            root.plan.base.file, page.version(root.plan.base.plasma), root.plan.base.when)
                    : i18n("With Plasma %1 (this system: Plasma %2)", page.version(root.plan.archive.plasma),
                           page.version(root.plan.plasma))
            }
            FormCard.FormTextDelegate {
                visible: root.comparing
                icon.name: "document-compare"
                text: root.comparing ? i18nc("%1 is a file name", "Changes read from %1 to this backup", root.plan.base.file) : ""
                description: i18n("Stop comparing to restore this backup.")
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

        CardHeader {
            title: root.comparing ? i18n("What differs") : i18n("What to restore")
        }
        Card {
            // Comparing: each category leads to its differences.
            Repeater {
                model: root.comparing
                    ? root.categories.filter(c => root.changeCount(c.id) + root.fileCount(c.id) > 0) : []
                delegate: FormCard.FormButtonDelegate {
                    required property var modelData
                    text: modelData.title
                    description: root.summary(modelData.id)
                    onClicked: root.show(modelData.id)
                }
            }
            Repeater {
                model: root.comparing ? [] : root.categories.filter(c => (c.section || "plasma") === "plasma"
                    || root.changeCount(c.id) + root.fileCount(c.id) + root.leftSettings(c.id) > 0)
                delegate: FormCard.FormSwitchDelegate {
                    required property var modelData
                    readonly property int changes: root.changeCount(modelData.id)
                    readonly property int files: root.fileCount(modelData.id)
                    text: modelData.title
                    description: [root.summary(modelData.id), root.leftOutText(modelData.id)].filter(s => s).join("\n")
                    enabled: changes + files > 0
                    checked: changes + files > 0 && root.isRestored(modelData.id)
                    onToggled: root.setRestored(modelData.id, checked)

                    Tint { type: root.markOf(modelData.id) }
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
                    missing ? i18ncp("things to install", "%1 from the KDE Store", "%1 from the KDE Store", missing) : ""
                ].filter(s => s).join(", ")
                icon.name: "get-hot-new-stuff"
                onClicked: root.show("store")
            }
            FormCard.FormButtonDelegate {
                visible: root.added.total > 0 || (!!root.plan && !root.comparing && root.plan.added_skipped.length > 0)
                text: i18n("Added files")
                description: root.addedSummary
                icon.name: "document-multiple"
                onClicked: root.show("added")

                Tint { type: root.added.taken < root.added.total ? Kirigami.MessageType.Warning : Kirigami.MessageType.Information }
            }
        }

        CardHeader {
            visible: root.plan !== null && (root.notes.length > 0 || root.missingApps.length > 0
                || root.missingDesigns.length > 0)
            title: i18n("Good to know")
        }
        Repeater {
            model: root.notes
            delegate: Kirigami.InlineMessage {
                required property var modelData
                Layout.fillWidth: true
                Layout.maximumWidth: Sizes.cardWidthIn(page.width, Sizes.cardWidth)
                Layout.alignment: Qt.AlignHCenter
                Layout.bottomMargin: Kirigami.Units.smallSpacing
                visible: true
                type: modelData.warning ? Kirigami.MessageType.Warning : Kirigami.MessageType.Information
                text: modelData.text
            }
        }
        // Collapsed by hand: FormCard.FormDelegateCollapsible only exists since Kirigami
        // Addons 1.14.
        Card {
            id: launchers
            property bool expanded: false
            visible: root.missingApps.length > 0

            FormCard.FormButtonDelegate {
                text: root.plan ? i18np("%1 application or command will not work here", "%1 applications or commands will not work here", root.missingApps.length) : ""
                description: root.missingApps.length === 1
                    ? i18n("Its application or script is not on this system.")
                    : i18n("Their applications or scripts are not on this system.")
                trailingLogo.direction: launchers.expanded ? Qt.UpArrow : Qt.DownArrow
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

        Card {
            id: designs
            property bool expanded: false
            visible: root.missingDesigns.length > 0

            FormCard.FormButtonDelegate {
                text: i18np("%1 design or font is missing on this system", "%1 designs or fonts are missing on this system",
                            root.missingDesigns.length)
                description: i18n("Your settings use designs or fonts this system does not have. Best install them before restoring, from your distribution's packages or the KDE Store.")
                trailingLogo.direction: designs.expanded ? Qt.UpArrow : Qt.DownArrow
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

        CardHeader {
            visible: savedScreens.visible
            title: i18n("Not restored, for information")
        }
        Card {
            id: savedScreens
            visible: !root.comparing && !!root.plan && root.plan.archive.screens.length > 0
            FormCard.FormTextDelegate {
                icon.name: "video-display"
                text: i18n("Display arrangement")
                description: root.plan ? page.screens(root.plan.archive.screens) : ""
            }
        }
    }
}
