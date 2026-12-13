import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import QtQuick.Dialogs
import org.kde.kirigami as Kirigami
import org.kde.kirigamiaddons.formcard as FormCard

FormCard.FormCardPage {
    id: page

    title: "Save your settings"

    property var chosen: backend.categories.map(c => c.id)
    property var preview: null
    property bool previewing: false
    property string savedTo: ""

    function refresh() {
        if (backend.busy) {
            refreshTimer.restart()
            return
        }
        previewing = true
        backend.previewSave(chosen, bundleSwitch.checked)
    }

    function toggle(id, on) {
        const ids = chosen.filter(x => x !== id)
        if (on) {
            ids.push(id)
        }
        chosen = ids
        savedTo = ""
        refreshTimer.restart()
    }

    function summary(id) {
        if (!preview) {
            return ""
        }
        const found = preview.categories.find(c => c.id === id)
        if (!found) {
            return "Nothing to save on this system"
        }
        let text = found.configFiles.length + (found.configFiles.length === 1 ? " settings file" : " settings files")
        if (found.files > 0) {
            text += ", " + found.files + " other files (" + found.size + ")"
        }
        return text
    }

    Component.onCompleted: refresh()

    Timer {
        id: refreshTimer
        interval: 300
        onTriggered: page.refresh()
    }

    Connections {
        target: backend
        function onSavePreviewReady(view) {
            page.preview = view
            page.previewing = false
        }
        function onSaved(path, size) {
            page.savedTo = path + " (" + size + ")"
        }
        function onFailed(message) {
            page.previewing = false
        }
    }

    FormCard.FormHeader {
        title: "What to save"
    }

    FormCard.FormCard {
        Repeater {
            model: backend.categories

            delegate: FormCard.FormCheckDelegate {
                required property var modelData
                text: modelData.title
                description: (modelData.description ? modelData.description + "\n" : "") + page.summary(modelData.id)
                checked: page.chosen.indexOf(modelData.id) >= 0
                onToggled: page.toggle(modelData.id, checked)
            }
        }
    }

    FormCard.FormHeader {
        title: "Things from the KDE Store"
    }

    FormCard.FormCard {
        FormCard.FormSwitchDelegate {
            id: bundleSwitch
            text: "Include their files"
            description: "Without them, the backup only notes what you installed, and you install it again from the store. With them, a restore can install them itself."
            onToggled: {
                page.savedTo = ""
                refreshTimer.restart()
            }
        }

        FormCard.FormTextDelegate {
            visible: page.preview !== null
            text: page.preview ? page.preview.store + " installed from the store" : ""
            description: {
                if (!page.preview || !bundleSwitch.checked) {
                    return ""
                }
                let lines = page.preview.storeNotBundled.map(s => s.name + ": " + s.reason)
                return lines.length ? "Only noted, not included:\n" + lines.join("\n") : "All included"
            }
        }
    }

    FormCard.FormCard {
        Layout.topMargin: Kirigami.Units.largeSpacing * 2

        FormCard.FormTextDelegate {
            visible: page.preview !== null
            text: page.preview ? "Also saved" : ""
            description: page.preview
                ? page.preview.favourites + " launcher favourites, and the defaults of "
                  + page.preview.defaults + " settings, to spot defaults that change with a new Plasma version"
                : ""
        }

        FormCard.FormButtonDelegate {
            text: "Save backup…"
            icon.name: "document-save"
            enabled: page.chosen.length > 0 && !backend.busy
            onClicked: saveDialog.open()
        }
    }

    Kirigami.InlineMessage {
        Layout.fillWidth: true
        Layout.maximumWidth: Kirigami.Units.gridUnit * 30
        Layout.alignment: Qt.AlignHCenter
        Layout.topMargin: Kirigami.Units.largeSpacing
        visible: page.savedTo !== ""
        type: Kirigami.MessageType.Positive
        text: "Saved to " + page.savedTo
    }

    FileDialog {
        id: saveDialog
        title: "Save backup"
        fileMode: FileDialog.SaveFile
        nameFilters: ["Keepsake backups (*.keepsake.tar.gz)", "All files (*)"]
        selectedFile: "file://" + backend.suggestedName
        onAccepted: backend.save(selectedFile.toString(), page.chosen, bundleSwitch.checked)
    }
}
