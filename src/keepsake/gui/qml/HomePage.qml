import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami

Kirigami.Page {
    id: page

    signal saveRequested()
    signal restoreRequested()

    title: "Keepsake"

    component Choice: Kirigami.AbstractCard {
        id: choice

        property string iconName
        property string heading
        property string summary

        Layout.fillWidth: true
        Layout.maximumWidth: Kirigami.Units.gridUnit * 28
        Layout.alignment: Qt.AlignHCenter
        showClickFeedback: true

        contentItem: RowLayout {
            spacing: Kirigami.Units.largeSpacing * 2

            Kirigami.Icon {
                source: choice.iconName
                Layout.preferredWidth: Kirigami.Units.iconSizes.huge
                Layout.preferredHeight: Kirigami.Units.iconSizes.huge
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: Kirigami.Units.smallSpacing

                Kirigami.Heading {
                    Layout.fillWidth: true
                    level: 2
                    text: choice.heading
                    wrapMode: Text.Wrap
                }
                QQC2.Label {
                    Layout.fillWidth: true
                    text: choice.summary
                    wrapMode: Text.Wrap
                    opacity: 0.8
                }
            }
        }
    }

    ColumnLayout {
        anchors.centerIn: parent
        width: Math.min(parent.width - Kirigami.Units.gridUnit * 2, Kirigami.Units.gridUnit * 28)
        spacing: Kirigami.Units.largeSpacing * 2

        Choice {
            iconName: "document-save"
            heading: "Save a backup"
            summary: backend.lastSave
                ? "Your settings, panels and shortcuts in one file. Last backup: "
                  + backend.lastSave.when + ", " + backend.lastSave.name
                : "Your settings, panels and shortcuts in one file, to take to a fresh install."
            onClicked: page.saveRequested()
        }

        Choice {
            iconName: "document-revert"
            heading: "Restore a backup"
            summary: "Bring your settings back from a backup. You see what changes before anything is changed."
            onClicked: page.restoreRequested()
        }
    }
}
