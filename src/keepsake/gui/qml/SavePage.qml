import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import QtQuick.Dialogs
import org.kde.kirigami as Kirigami
import org.kde.kirigamiaddons.formcard as FormCard

FormCard.FormCardPage {
    id: page

    title: "Save a backup"

    property var chosen: backend.categories.map(c => c.id)
    property var preview: null
    property bool previewing: false
    property bool saving: false

    readonly property real columnWidth: Kirigami.Units.gridUnit * 32
    readonly property bool wide: width > columnWidth * 2 + Kirigami.Units.gridUnit * 2

    actions: [
        Kirigami.Action {
            text: "Save…"
            icon.name: "document-save"
            enabled: page.chosen.length > 0 && !backend.busy
            onTriggered: saveDialog.open()
        }
    ]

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
        refreshTimer.restart()
    }

    function summary(id) {
        if (!preview) {
            return "…"
        }
        if (id === "favourites") {
            return preview.favourites + " favourites, and the order of each launcher"
        }
        const found = preview.categories.find(c => c.id === id)
        if (!found) {
            return "Nothing to save on this system"
        }
        let text = found.configFiles.join(", ")
        if (found.files > 0) {
            text += "; " + found.files + " other files, " + found.size
        }
        return text
    }

    header: QQC2.ProgressBar {
        visible: page.saving
        indeterminate: true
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
            page.saving = false
        }
        function onFailed(message) {
            page.previewing = false
            page.saving = false
        }
    }

    // Two columns on wide windows, one below the other on narrow ones.
    GridLayout {
        Layout.alignment: Qt.AlignHCenter | Qt.AlignTop
        Layout.fillWidth: !page.wide
        columns: page.wide ? 2 : 1
        columnSpacing: 0
        rowSpacing: 0

        ColumnLayout {
            Layout.alignment: Qt.AlignTop
            Layout.fillWidth: true
            Layout.preferredWidth: page.wide ? page.columnWidth : -1
            spacing: 0

            FormCard.FormHeader {
                title: "What to save"
            }

            FormCard.FormCard {
                Repeater {
                    model: backend.categories

                    delegate: FormCard.FormCheckDelegate {
                        required property var modelData
                        text: modelData.title
                        description: page.summary(modelData.id)
                        checked: page.chosen.indexOf(modelData.id) >= 0
                        enabled: !page.saving
                        onToggled: page.toggle(modelData.id, checked)
                    }
                }
            }

        }

        ColumnLayout {
            Layout.alignment: Qt.AlignTop
            Layout.fillWidth: true
            Layout.preferredWidth: page.wide ? page.columnWidth : -1
            spacing: 0

            // The last backup, which also answers "did it work?" after saving. Under a
            // header like the left column, so both columns start at the same height.
            FormCard.FormHeader {
                visible: backend.lastSave !== null
                title: "Last backup"
            }

            FormCard.FormCard {
                visible: backend.lastSave !== null

                FormCard.FormTextDelegate {
                    icon.name: "document-save"
                    text: backend.lastSave ? backend.lastSave.when : ""
                    description: backend.lastSave ? backend.lastSave.path + " (" + backend.lastSave.size + ")" : ""
                }
            }

            FormCard.FormHeader {
                title: "Things from the KDE Store"
            }

            FormCard.FormCard {
                FormCard.FormSwitchDelegate {
                    id: bundleSwitch
                    text: "Include their files"
                    description: "Without them, the backup notes what you installed, and you install it again from the store. With them, a restore can install them itself; the backup gets larger."
                    enabled: !page.saving
                    onToggled: refreshTimer.restart()
                }

                FormCard.FormTextDelegate {
                    visible: page.preview !== null
                    text: page.preview ? page.preview.store + " installed from the store" : ""
                    description: {
                        if (!page.preview || !bundleSwitch.checked) {
                            return ""
                        }
                        const lines = page.preview.storeNotBundled.map(s => s.name + ": " + s.reason)
                        return lines.length ? "Only noted:\n" + lines.join("\n") : "All included"
                    }
                }
            }

            FormCard.FormSectionText {
                visible: page.preview !== null
                text: page.preview
                    ? "Also saved: the defaults of " + page.preview.defaults
                      + " settings, to spot defaults that a newer Plasma version changes."
                    : ""
            }

            FormCard.FormSectionText {
                visible: page.saving
                text: backend.step + "…"
            }

        }
    }

    FileDialog {
        id: saveDialog
        title: "Save backup"
        fileMode: FileDialog.SaveFile
        nameFilters: ["Keepsake backups (*.keepsake.tar.gz)", "All files (*)"]
        selectedFile: "file://" + backend.suggestedName
        onAccepted: {
            page.saving = true
            backend.save(selectedFile.toString(), page.chosen, bundleSwitch.checked)
        }
    }
}
