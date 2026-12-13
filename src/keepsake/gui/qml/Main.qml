import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami

Kirigami.ApplicationWindow {
    id: root

    title: "Keepsake"
    width: Kirigami.Units.gridUnit * 42
    height: Kirigami.Units.gridUnit * 38
    minimumWidth: Kirigami.Units.gridUnit * 24
    minimumHeight: Kirigami.Units.gridUnit * 20

    function showSave() {
        if (pageStack.currentItem !== savePage) {
            pageStack.replace(savePage)
        }
    }

    function showRestore() {
        if (pageStack.currentItem !== restorePage) {
            pageStack.replace(restorePage)
        }
    }

    pageStack.initialPage: savePage
    pageStack.globalToolBar.style: Kirigami.ApplicationHeaderStyle.ToolBar

    SavePage {
        id: savePage
        visible: false
    }

    RestorePage {
        id: restorePage
        visible: false
    }

    footer: Kirigami.NavigationTabBar {
        actions: [
            Kirigami.Action {
                text: "Save"
                icon.name: "document-save"
                checked: root.pageStack.currentItem === savePage
                onTriggered: root.showSave()
            },
            Kirigami.Action {
                text: "Restore"
                icon.name: "document-revert"
                checked: root.pageStack.currentItem === restorePage
                onTriggered: root.showRestore()
            }
        ]
    }

    Connections {
        target: backend
        function onFailed(message) {
            root.showPassiveNotification(message, "long")
        }
    }

    // Saving and restoring take a while, and a restore stops the Plasma shell: without
    // this, the desktop would look as if it had crashed.
    QQC2.Popup {
        parent: QQC2.Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(Kirigami.Units.gridUnit * 22, root.width - Kirigami.Units.gridUnit * 2)
        modal: true
        closePolicy: QQC2.Popup.NoAutoClose
        visible: backend.busy && !savePage.previewing
        padding: Kirigami.Units.largeSpacing * 2

        contentItem: ColumnLayout {
            spacing: Kirigami.Units.largeSpacing

            Kirigami.Heading {
                Layout.fillWidth: true
                level: 3
                text: backend.step + "…"
                wrapMode: Text.Wrap
            }
            QQC2.ProgressBar {
                Layout.fillWidth: true
                indeterminate: backend.fraction < 0
                value: Math.max(0, backend.fraction)
            }
            QQC2.Label {
                Layout.fillWidth: true
                visible: restorePage.restoring
                wrapMode: Text.Wrap
                opacity: 0.8
                text: "Panels and the desktop disappear for a moment while they are restored."
            }
        }
    }
}
