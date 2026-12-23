import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import org.kde.kirigamiaddons.formcard as FormCard

// What a restore or an undo did, and what is left to do.
FormCard.FormCardPage {
    id: page

    title: undo ? (stopped ? "Undo stopped" : broughtBack ? "Brought back" : "Undone") : (stopped ? "Restore stopped" : "Restored")

    property var result
    property var plan
    // The result of an undo rather than of a restore.
    property bool undo: false
    // The undo of an undo: it brought back what the first one had taken back.
    property bool broughtBack: false
    // Stopped part-way: some files are written, the rest not.
    readonly property bool stopped: !!result.error
    readonly property bool changedAny: result.config_files.length > 0 || result.data_files > 0
        || result.removed.length > 0 || result.favourites_changed > 0

    readonly property var storeLeft: plan ? plan.store.filter(
        e => e.status === "missing" || (e.status === "bundled" && result.store_installed.indexOf(e.name) < 0)) : []

    actions: [
        Kirigami.Action {
            // Also after an undo: that takes the undo back.
            text: page.undo && !page.broughtBack ? "Bring it back" : "Undo"
            icon.name: "edit-undo"
            visible: page.changedAny
            onTriggered: root.askUndo(page.result.backup)
        },
        Kirigami.Action {
            text: "Done"
            icon.name: "dialog-ok"
            onTriggered: root.finishRestore()
        }
    ]

    Kirigami.PlaceholderMessage {
        Layout.fillWidth: true
        Layout.topMargin: Kirigami.Units.gridUnit * 2
        icon.name: page.stopped ? "data-error" : page.result.warnings.length ? "data-warning" : "data-success"
        text: page.stopped && !page.changedAny ? "Nothing was changed"
            : page.stopped ? (page.undo ? "The undo stopped part-way" : "The restore stopped part-way")
            : page.undo && !page.broughtBack ? "Your earlier settings are back" : "Your settings are back"
        explanation: !page.stopped
            ? (page.undo
                ? "Put back " + root.count(page.result.config_files.length, "file")
                    + (page.result.removed.length
                        ? " and took away " + root.count(page.result.removed.length, "new one", "new ones") : "")
                : "Restored " + root.count(page.result.config_files.length, "settings file") + " and "
                    + root.count(page.result.data_files, "other file"))
                + ". " + page.result.login_note
            : page.result.error + (!page.changedAny ? ""
                : "\n\nWritten until then: " + page.result.config_files.length + " of " + page.result.planned_config_files
                    + (page.undo ? (page.result.planned_config_files === 1 ? " file" : " files")
                        : (page.result.planned_config_files === 1 ? " settings file" : " settings files"))
                    + (page.result.planned_data_files
                        ? " and " + page.result.data_files + " of " + root.count(page.result.planned_data_files, "other file") : "")
                    + ". Their earlier versions are kept below."
                    + (page.undo ? " The start page offers to finish it." : ""))
    }

    Repeater {
        model: page.result.warnings
        delegate: Kirigami.InlineMessage {
            required property string modelData
            Layout.fillWidth: true
            Layout.maximumWidth: Kirigami.Units.gridUnit * 30
            Layout.alignment: Qt.AlignHCenter
            Layout.bottomMargin: Kirigami.Units.smallSpacing
            visible: true
            type: Kirigami.MessageType.Warning
            text: modelData
        }
    }

    FormCard.FormHeader {
        visible: !page.stopped && (page.result.installers_started.length > 0 || page.storeLeft.length > 0)
        title: "Still to do"
    }

    FormCard.FormCard {
        visible: !page.stopped && (page.result.installers_started.length > 0 || page.storeLeft.length > 0)

        FormCard.FormTextDelegate {
            visible: page.result.installers_started.length > 0
            icon.name: "utilities-terminal"
            text: "Installers are running"
            description: page.result.installers_started.join(", ")
                + "\nThey run in windows of their own, which can take a moment to appear. Follow and close each one."
        }

        Repeater {
            model: page.storeLeft
            delegate: FormCard.FormButtonDelegate {
                required property var modelData
                text: modelData.name
                description: modelData.kind + ": install it from the KDE Store"
                icon.name: "plasmadiscover"
                onClicked: backend.showInDiscover(modelData.index)
            }
        }
    }

    FormCard.FormHeader {
        visible: page.changedAny
        title: "Earlier versions"
    }

    FormCard.FormCard {
        visible: page.changedAny
        FormCard.FormButtonDelegate {
            icon.name: "folder-open"
            text: "Show the files as they were before"
            description: page.result.backup
                + (page.stopped ? "\nrestore.json lists each changed setting, stopped.json what was written." : "")
            onClicked: Qt.openUrlExternally("file://" + page.result.backup)
        }
    }
}
