import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import org.kde.kirigamiaddons.formcard as FormCard

// What a restore did, and what is left to do.
FormCard.FormCardPage {
    id: page

    title: "Restored"

    property var result
    property var plan

    readonly property var storeLeft: plan ? plan.store.filter(
        e => e.status === "missing" || (e.status === "bundled" && result.store_installed.indexOf(e.name) < 0)) : []

    actions: [
        Kirigami.Action {
            text: "Done"
            icon.name: "dialog-ok"
            onTriggered: applicationWindow().goHome()
        }
    ]

    Kirigami.PlaceholderMessage {
        Layout.fillWidth: true
        Layout.topMargin: Kirigami.Units.gridUnit * 2
        icon.name: page.result.warnings.length ? "data-warning" : "data-success"
        text: "Your settings are back"
        explanation: "Restored " + page.result.config_files.length + " settings files and "
            + page.result.data_files + " other files. Some changes only take effect after logging out and back in."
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
        visible: page.result.installers_started.length > 0 || page.storeLeft.length > 0
        title: "Still to do"
    }

    FormCard.FormCard {
        visible: page.result.installers_started.length > 0 || page.storeLeft.length > 0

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
            onClicked: Qt.openUrlExternally("file://" + page.result.backup)
        }
    }
}
