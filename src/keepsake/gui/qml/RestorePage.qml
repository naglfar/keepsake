import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import QtQuick.Dialogs
import org.kde.kirigami as Kirigami
import org.kde.kirigamiaddons.formcard as FormCard

FormCard.FormCardPage {
    id: page

    title: "Restore from a backup"

    property var plan: null
    property var result: null
    property var choices: ({})
    property bool restoring: false

    readonly property var decisions: plan ? plan.decisions : []
    readonly property var storeEntries: plan ? plan.store.filter(e => e.status !== "installed") : []
    readonly property int undecided: decisions.filter(d => !(d.index in choices)).length

    Connections {
        target: backend
        function onPlanReady(view) {
            page.plan = view
            page.result = null
            page.choices = {}
        }
        function onRestored(report) {
            page.result = report
            page.restoring = false
        }
        function onFailed(message) {
            page.restoring = false
        }
    }

    FormCard.FormCard {
        Layout.topMargin: Kirigami.Units.largeSpacing * 2

        FormCard.FormButtonDelegate {
            text: page.plan ? "Open another backup…" : "Open a backup…"
            icon.name: "document-open"
            enabled: !backend.busy
            onClicked: openDialog.open()
        }

        FormCard.FormTextDelegate {
            visible: page.plan !== null
            text: page.plan ? page.plan.file : ""
            description: page.plan
                ? "Saved " + page.plan.archive.created + " with Plasma " + page.plan.archive.plasma
                  + "; this system has Plasma " + page.plan.plasma
                : ""
        }
    }

    // -- what a restore changes -------------------------------------------------------

    FormCard.FormHeader {
        visible: page.plan !== null
        title: "What changes"
    }

    FormCard.FormCard {
        visible: page.plan !== null

        Repeater {
            model: page.plan ? page.plan.categoryList : []
            delegate: FormCard.FormTextDelegate {
                required property var modelData
                text: modelData.title
                description: modelData.lines.join("\n")
            }
        }

        FormCard.FormTextDelegate {
            visible: page.plan !== null && page.plan.favourites !== null
            text: "Launcher favourites"
            description: page.plan && page.plan.favourites
                ? page.plan.favourites.add.length + " to add, " + page.plan.favourites.remove.length
                  + " to remove, " + page.plan.favourites.unchanged + " unchanged"
                : ""
        }

        FormCard.FormTextDelegate {
            visible: page.plan !== null && page.plan.empty
            text: "Nothing to restore"
            description: "This system already matches the backup."
        }
    }

    // -- changed defaults -------------------------------------------------------------

    FormCard.FormHeader {
        visible: page.decisions.length > 0
        title: "Defaults that changed"
    }

    FormCard.FormSectionText {
        visible: page.decisions.length > 0
        text: "You used the default for these settings, and this Plasma version has a different one. Keep what you had, or take the new default?"
    }

    FormCard.FormCard {
        visible: page.decisions.length > 0

        Repeater {
            model: page.decisions
            delegate: ColumnLayout {
                id: decision
                required property var modelData
                Layout.fillWidth: true
                spacing: 0

                function choose(choice) {
                    backend.setDecision(modelData.index, choice)
                    const next = Object.assign({}, page.choices)
                    next[modelData.index] = choice
                    page.choices = next
                }

                FormCard.FormTextDelegate {
                    text: decision.modelData.key
                    description: decision.modelData.file + " [" + decision.modelData.group + "]"
                }
                FormCard.FormRadioDelegate {
                    text: "Keep the old behaviour: " + decision.modelData.old_default
                    checked: page.choices[decision.modelData.index] === "keep"
                    onToggled: if (checked) decision.choose("keep")
                }
                FormCard.FormRadioDelegate {
                    text: "Take the new default: " + decision.modelData.new_default
                    checked: page.choices[decision.modelData.index] === "adopt"
                    onToggled: if (checked) decision.choose("adopt")
                }
            }
        }
    }

    // -- KDE Store --------------------------------------------------------------------

    FormCard.FormHeader {
        visible: page.storeEntries.length > 0
        title: "Things from the KDE Store missing here"
    }

    FormCard.FormCard {
        visible: page.storeEntries.length > 0

        Repeater {
            model: page.storeEntries
            delegate: Loader {
                required property var modelData
                Layout.fillWidth: true
                sourceComponent: modelData.status === "bundled" ? bundledEntry : missingEntry

                Component {
                    id: bundledEntry
                    FormCard.FormCheckDelegate {
                        text: modelData.name
                        description: {
                            let lines = [modelData.kind + ", install from the backup ("
                                         + modelData.files + (modelData.files === 1 ? " file)" : " files)")]
                            if (modelData.installer) {
                                lines.push("Then runs: " + modelData.installer.join(" "))
                            } else if (modelData.executables) {
                                lines.push("Contains code")
                            }
                            return lines.join("\n")
                        }
                        checked: modelData.install
                        onToggled: backend.setInstall(modelData.index, checked)
                    }
                }
                Component {
                    id: missingEntry
                    FormCard.FormButtonDelegate {
                        text: modelData.name
                        description: modelData.kind + (modelData.reason
                            ? ", not in the backup: " + modelData.reason
                            : ", install it from the store")
                        icon.name: "plasmadiscover"
                        onClicked: backend.showInDiscover(modelData.index)
                    }
                }
            }
        }
    }

    // -- notes ------------------------------------------------------------------------

    FormCard.FormHeader {
        visible: page.plan !== null && page.plan.notes.length > 0
        title: "Screens and activities"
    }

    FormCard.FormCard {
        visible: page.plan !== null && page.plan.notes.length > 0
        Repeater {
            model: page.plan ? page.plan.notes : []
            delegate: FormCard.FormTextDelegate {
                required property string modelData
                text: modelData
                textItem.wrapMode: Text.Wrap
                textItem.elide: Text.ElideNone
            }
        }
    }

    FormCard.FormHeader {
        visible: page.plan !== null && page.plan.missing_apps.length > 0
        title: "Launchers that will not work here"
    }

    FormCard.FormCard {
        visible: page.plan !== null && page.plan.missing_apps.length > 0
        Repeater {
            model: page.plan ? page.plan.missing_apps : []
            delegate: FormCard.FormTextDelegate {
                required property var modelData
                text: modelData.app
                description: modelData.reason + "\nUsed in: " + modelData.places.join(", ")
            }
        }
    }

    // -- restore ----------------------------------------------------------------------

    FormCard.FormCard {
        Layout.topMargin: Kirigami.Units.largeSpacing * 2
        visible: page.plan !== null && !page.plan.empty && page.result === null

        FormCard.FormButtonDelegate {
            text: "Restore…"
            icon.name: "document-revert"
            enabled: page.undecided === 0 && !backend.busy
            description: page.undecided > 0
                ? "Decide on the changed defaults first"
                : "The files it changes are backed up first"
            onClicked: confirm.open()
        }
    }

    Kirigami.InlineMessage {
        Layout.fillWidth: true
        Layout.maximumWidth: Kirigami.Units.gridUnit * 30
        Layout.alignment: Qt.AlignHCenter
        Layout.topMargin: Kirigami.Units.largeSpacing
        visible: page.result !== null
        type: page.result && page.result.warnings.length ? Kirigami.MessageType.Warning : Kirigami.MessageType.Positive
        text: {
            if (!page.result) {
                return ""
            }
            const r = page.result
            let lines = ["Restored " + r.config_files.length + " settings files and " + r.data_files + " other files."]
            if (r.installers_started.length) {
                lines.push("Installers started for " + r.installers_started.join(", ") + "; they run in windows of their own.")
            }
            lines = lines.concat(r.warnings)
            lines.push("Earlier versions of the changed files: " + r.backup)
            lines.push("Some changes only take effect after logging out and back in.")
            return lines.join("\n")
        }
    }

    Kirigami.PromptDialog {
        id: confirm
        title: "Restore now?"
        subtitle: "Keepsake stops the Plasma shell while it writes, so panels and the desktop disappear for a moment. Every file it changes is backed up first."
        standardButtons: Kirigami.Dialog.Ok | Kirigami.Dialog.Cancel
        onAccepted: {
            page.restoring = true
            backend.restore()
        }
    }

    FileDialog {
        id: openDialog
        title: "Open backup"
        fileMode: FileDialog.OpenFile
        nameFilters: ["Keepsake backups (*.keepsake.tar.gz)", "All files (*)"]
        onAccepted: backend.openArchive(selectedFile.toString())
    }
}
