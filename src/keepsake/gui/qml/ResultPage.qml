import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import org.kde.kirigamiaddons.formcard as FormCard

// What a restore or an undo did, and what is left to do.
FormCard.FormCardPage {
    id: page

    title: undo
        ? (stopped ? i18n("Undo stopped") : broughtBack ? i18nc("a restore was", "Brought back") : i18nc("a restore was", "Undone"))
        : (stopped ? i18n("Restore stopped") : i18nc("the settings are", "Restored"))

    property var result
    property var plan
    // The result of an undo rather than of a restore.
    property bool undo: false
    // The undo of an undo: it brought back what the first one had taken back.
    property bool broughtBack: false
    // Stopped part-way: some files are written, the rest not.
    readonly property bool stopped: !!result.error
    readonly property bool changedAny: result.config_files.length > 0 || result.data_files > 0
        || result.removed.length > 0 || result.favorites_changed > 0

    readonly property var storeLeft: plan ? plan.store.filter(
        e => e.status === "missing" || (e.status === "bundled" && result.store_installed.indexOf(e.name) < 0)) : []

    actions: [
        Kirigami.Action {
            // Also after an undo: that takes the undo back.
            text: page.undo && !page.broughtBack ? i18n("Bring it back") : i18nc("a button", "Undo")
            icon.name: "edit-undo"
            visible: page.changedAny
            onTriggered: root.askUndo(page.result.backup)
        },
        Kirigami.Action {
            text: i18nc("a button", "Done")
            icon.name: "dialog-ok"
            onTriggered: root.finishRestore()
        }
    ]

    Kirigami.PlaceholderMessage {
        // As wide as the text in the cards below.
        Layout.fillWidth: true
        Layout.maximumWidth: Sizes.cardWidthIn(page.width, Sizes.cardWidth) - (Sizes.cardPadding + 1) * 2
        Layout.alignment: Qt.AlignHCenter
        Layout.topMargin: Kirigami.Units.gridUnit * 2
        Layout.bottomMargin: Kirigami.Units.largeSpacing
        icon.name: page.stopped ? "data-error" : page.result.warnings.length ? "data-warning" : "data-success"
        text: page.stopped && !page.changedAny ? i18n("Nothing was changed")
            : page.stopped ? (page.undo ? i18n("The undo stopped part-way") : i18n("The restore stopped part-way"))
            : page.undo && !page.broughtBack ? i18n("Your earlier settings are back") : i18n("Your settings are back")
        // Only for a fault of Keepsake's own; a full disk needs no report.
        helpfulAction: Kirigami.Action {
            enabled: !!page.result.details
            icon.name: "tools-report-bug"
            text: i18n("Show details")
            onTriggered: faultDialog.show(page.result.details)
        }
        // Whole sentences one after the other: each has a number of its own.
        explanation: {
            const done = page.result
            const settings = done.config_files.length
            if (page.stopped) {
                let lines = [done.error]
                if (page.changedAny) {
                    lines.push("", page.undo
                        ? i18np("%2 of %1 file was changed.", "%2 of %1 files were changed.",
                                done.planned_config_files, settings)
                        : i18np("%2 of %1 settings file was changed.", "%2 of %1 settings files were changed.",
                                done.planned_config_files, settings))
                    if (done.planned_data_files) {
                        lines.push(i18np("%2 of %1 other file was changed.", "%2 of %1 other files were changed.",
                                         done.planned_data_files, done.data_files))
                    }
                    if (page.undo) {
                        lines.push(i18n("The automatic backup has their earlier versions."), i18n("The start page offers to finish it."))
                    } else {
                        lines.push(i18n("“Undo” brings back the previous state."))
                    }
                }
                return lines.join("\n")
            }
            const taken = done.removed.length
            const sentences = page.undo
                ? [i18np("Restored %1 file.", "Restored %1 files.", settings),
                   taken ? i18np("Removed %1 new one.", "Removed %1 new ones.", taken) : ""]
                : [settings || !done.data_files ? i18np("Restored %1 settings file.", "Restored %1 settings files.", settings) : "",
                   done.data_files ? i18np("Restored %1 other file.", "Restored %1 other files.", done.data_files) : ""]
            return sentences.concat(done.login_note).filter(s => s).join(" ")
        }
    }

    Repeater {
        model: page.result.warnings
        delegate: Kirigami.InlineMessage {
            required property string modelData
            Layout.fillWidth: true
            Layout.maximumWidth: Sizes.cardWidthIn(page.width, Sizes.cardWidth)
            Layout.alignment: Qt.AlignHCenter
            Layout.bottomMargin: Kirigami.Units.smallSpacing
            visible: true
            type: Kirigami.MessageType.Warning
            text: modelData
        }
    }

    CardHeader {
        visible: !page.stopped && (page.result.installers_started.length > 0 || page.storeLeft.length > 0)
        title: i18n("Still to do")
    }

    Card {
        visible: !page.stopped && (page.result.installers_started.length > 0 || page.storeLeft.length > 0)

        FormCard.FormTextDelegate {
            visible: page.result.installers_started.length > 0
            icon.name: "utilities-terminal"
            text: i18n("Installers are running")
            description: page.result.installers_started.join(", ")
                + "\n" + i18n("They run in windows of their own, which can take a moment to appear. Follow and close each one.")
        }

        Repeater {
            model: page.storeLeft
            delegate: ExternalRow {
                required property var modelData
                text: modelData.name
                description: i18nc("%1 is a kind of thing, such as Icon theme", "%1: install it from the KDE Store", modelData.kind)
                icon.name: "plasmadiscover"
                onClicked: backend.showInDiscover(modelData.index)
            }
        }
    }

    CardHeader {
        visible: page.changedAny
        title: i18n("Automatic backup")
    }

    Card {
        visible: page.changedAny
        ExternalRow {
            icon.name: "folder-open"
            text: i18n("Open automatic backup folder")
            description: page.result.backup
                + (page.stopped ? "\n" + i18n("%1 lists each changed setting, %2 what was written.", "restore.json", "stopped.json") : "")
            onClicked: Qt.openUrlExternally("file://" + page.result.backup)
        }
    }
}
