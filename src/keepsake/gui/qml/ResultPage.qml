import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import org.kde.kirigamiaddons.formcard as FormCard

// What a restore did, and what is left to do.
FormCard.FormCardPage {
    id: page

    title: stopped ? "Restore stopped" : "Restored"

    property var result
    property var plan
    // Stopped part-way: some files are written, the rest not.
    readonly property bool stopped: !!result.error
    readonly property bool changedAny: result.config_files.length > 0 || result.data_files > 0

    readonly property var storeLeft: plan ? plan.store.filter(
        e => e.status === "missing" || (e.status === "bundled" && result.store_installed.indexOf(e.name) < 0)) : []

    actions: [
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
        text: page.stopped ? "The restore stopped part-way" : "Your settings are back"
        explanation: !page.stopped
            ? "Restored " + root.count(page.result.config_files.length, "settings file") + " and "
                + root.count(page.result.data_files, "other file") + ". Some changes only take effect after logging out and back in."
            : page.result.error + "\n\n" + (!page.changedAny ? "Nothing was changed."
                : "Written until then: " + page.result.config_files.length + " of " + page.result.planned_config_files
                    + (page.result.planned_config_files === 1 ? " settings file" : " settings files")
                    + (page.result.planned_data_files
                        ? " and " + page.result.data_files + " of " + root.count(page.result.planned_data_files, "other file") : "")
                    + ". Their earlier versions are kept below.")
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
        title: "Earlier versions"
    }

    FormCard.FormCard {
        FormCard.FormButtonDelegate {
            icon.name: "folder-open"
            text: "Show the files as they were before"
            description: page.result.backup
                + (page.stopped ? "\nrestore.json lists each changed setting, stopped.json what was written." : "")
            onClicked: Qt.openUrlExternally("file://" + page.result.backup)
        }
    }
}
