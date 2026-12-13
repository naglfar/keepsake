import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import org.kde.kirigamiaddons.formcard as FormCard

// The restore plan of an opened backup. States: reading the backup, reviewing the plan,
// restoring (the page shows the progress itself; the Plasma shell restarts meanwhile).
FormCard.FormCardPage {
    id: page

    title: plan ? "Restore " + plan.file : "Restore a backup"

    property var plan: null
    property var choices: ({})
    property string phase: "reading"

    readonly property real columnWidth: Kirigami.Units.gridUnit * 32
    // Two columns only when the second has something to show besides the closing note.
    readonly property bool sideContent: plan !== null && !plan.empty && (bundled.length > 0
        || missing.length > 0 || plan.notes.length > 0 || plan.missing_apps.length > 0)
    readonly property bool wide: sideContent && width > columnWidth * 2 + Kirigami.Units.gridUnit * 2

    readonly property var decisions: plan ? plan.decisions : []
    readonly property int undecided: decisions.filter(d => !(d.index in choices)).length
    readonly property var bundled: plan ? plan.store.filter(e => e.status === "bundled") : []
    readonly property var missing: plan ? plan.store.filter(e => e.status === "missing") : []

    actions: [
        Kirigami.Action {
            text: "Restore…"
            icon.name: "document-revert"
            visible: page.phase === "review"
            enabled: page.plan !== null && !page.plan.empty && page.undecided === 0 && !backend.busy
            onTriggered: confirm.open()
        }
    ]

    Connections {
        target: backend
        function onPlanReady(view) {
            page.plan = view
            page.choices = {}
            page.phase = "review"
        }
        function onRestored(report) {
            applicationWindow().pageStack.replace(Qt.resolvedUrl("ResultPage.qml"), {
                result: report,
                plan: page.plan
            })
        }
        function onFailed(message) {
            if (page.phase === "reading") {
                applicationWindow().goHome()
            } else {
                page.phase = "review"
            }
        }
    }

    function choose(index, choice) {
        backend.setDecision(index, choice)
        const next = Object.assign({}, choices)
        next[index] = choice
        choices = next
    }

    header: ColumnLayout {
        spacing: 0
        visible: page.phase === "review" && (page.undecided > 0 || (page.plan !== null && page.plan.empty))

        Kirigami.InlineMessage {
            Layout.fillWidth: true
            position: Kirigami.InlineMessage.Position.Header
            visible: page.undecided > 0
            type: Kirigami.MessageType.Information
            text: page.undecided === 1
                ? "1 setting needs your decision before restoring."
                : page.undecided + " settings need your decision before restoring."
        }
        Kirigami.InlineMessage {
            Layout.fillWidth: true
            position: Kirigami.InlineMessage.Position.Header
            visible: page.plan !== null && page.plan.empty
            type: Kirigami.MessageType.Positive
            text: "This system already matches the backup; there is nothing to restore."
        }
    }

    // -- reading and restoring: the page shows what is going on ---------------------

    Kirigami.LoadingPlaceholder {
        Layout.alignment: Qt.AlignCenter
        Layout.topMargin: Kirigami.Units.gridUnit * 6
        Layout.preferredWidth: Kirigami.Units.gridUnit * 20
        visible: page.phase !== "review"
        determinate: page.phase === "restoring"
        progressBar.value: Math.max(0, backend.fraction)
        text: page.phase === "reading" ? "Reading the backup…" : backend.step + "…"
    }

    QQC2.Label {
        Layout.alignment: Qt.AlignHCenter
        Layout.maximumWidth: Kirigami.Units.gridUnit * 20
        visible: page.phase === "restoring"
        wrapMode: Text.Wrap
        horizontalAlignment: Text.AlignHCenter
        opacity: 0.8
        text: "Panels and the desktop disappear for a moment while they are restored."
    }

    // -- the plan ---------------------------------------------------------------------

    GridLayout {
        Layout.alignment: Qt.AlignHCenter | Qt.AlignTop
        Layout.fillWidth: !page.wide
        visible: page.phase === "review" && page.plan !== null
        columns: page.wide ? 2 : 1
        columnSpacing: 0
        rowSpacing: 0

      ColumnLayout {
        Layout.alignment: Qt.AlignTop
        Layout.fillWidth: true
        Layout.preferredWidth: page.wide ? page.columnWidth : -1
        spacing: 0

        FormCard.FormHeader {
            title: "Backup"
        }

        FormCard.FormCard {
            FormCard.FormTextDelegate {
                icon.name: "document-open-recent"
                text: page.plan ? "Saved " + page.plan.archive.created.replace("T", " ").slice(0, 16) : ""
                description: page.plan
                    ? "With Plasma " + page.plan.archive.plasma + "; this system has Plasma " + page.plan.plasma
                    : ""
            }
        }

        Repeater {
            model: page.plan ? page.plan.categoryList : []

            delegate: ColumnLayout {
                id: category
                required property var modelData
                readonly property var decisions: page.decisions.filter(d => d.category === modelData.id)

                Layout.fillWidth: true
                spacing: 0

                FormCard.FormHeader {
                    title: category.modelData.title
                }
                FormCard.FormCard {
                    Repeater {
                        model: category.modelData.lines
                        delegate: FormCard.FormTextDelegate {
                            required property string modelData
                            text: modelData
                        }
                    }

                    FormCard.FormTextDelegate {
                        visible: category.modelData.id === "favourites" && page.plan.favourites !== null
                        text: "Favourites"
                        description: page.plan && page.plan.favourites
                            ? page.plan.favourites.add.length + " to add, " + page.plan.favourites.remove.length
                              + " to remove, " + page.plan.favourites.unchanged + " unchanged"
                            : ""
                    }

                    // Changed defaults sit with the category they belong to.
                    Repeater {
                        model: category.decisions
                        delegate: ColumnLayout {
                            id: decision
                            required property var modelData
                            Layout.fillWidth: true
                            spacing: 0

                            FormCard.FormDelegateSeparator {}
                            FormCard.FormTextDelegate {
                                icon.name: "dialog-question"
                                text: "Default changed: " + decision.modelData.key
                                description: "You used the default. " + decision.modelData.file + " ["
                                    + decision.modelData.group + "]"
                            }
                            FormCard.FormRadioDelegate {
                                text: "Keep the old behaviour (" + decision.modelData.old_default + ")"
                                checked: page.choices[decision.modelData.index] === "keep"
                                onToggled: if (checked) page.choose(decision.modelData.index, "keep")
                            }
                            FormCard.FormRadioDelegate {
                                text: "Take the new default (" + decision.modelData.new_default + ")"
                                checked: page.choices[decision.modelData.index] === "adopt"
                                onToggled: if (checked) page.choose(decision.modelData.index, "adopt")
                            }
                        }
                    }
                }
            }
        }

      }

      // What else to do or know: store items, notes, launchers.
      ColumnLayout {
        Layout.alignment: Qt.AlignTop
        Layout.fillWidth: true
        Layout.preferredWidth: page.wide ? page.columnWidth : -1
        spacing: 0


        FormCard.FormHeader {
            visible: page.bundled.length > 0
            title: "Install from the backup"
        }

        FormCard.FormCard {
            visible: page.bundled.length > 0

            Repeater {
                model: page.bundled
                delegate: FormCard.FormCheckDelegate {
                    required property var modelData
                    text: modelData.name
                    description: {
                        let lines = [modelData.kind + ", " + modelData.files
                                     + (modelData.files === 1 ? " file" : " files")]
                        if (modelData.installer) {
                            lines.push("Then runs its installer: " + modelData.installer.join(" "))
                        } else if (modelData.executables) {
                            lines.push("Contains code")
                        }
                        return lines.join("\n")
                    }
                    checked: modelData.install
                    onToggled: backend.setInstall(modelData.index, checked)
                }
            }
        }

        FormCard.FormHeader {
            visible: page.missing.length > 0
            title: "Install from the KDE Store"
        }

        FormCard.FormCard {
            visible: page.missing.length > 0

            Repeater {
                model: page.missing
                delegate: FormCard.FormButtonDelegate {
                    required property var modelData
                    text: modelData.name
                    description: modelData.kind + (modelData.reason ? "; " + modelData.reason : "")
                    icon.name: "plasmadiscover"
                    onClicked: backend.showInDiscover(modelData.index)
                }
            }
        }

        // -- notes --------------------------------------------------------------------

        FormCard.FormHeader {
            visible: page.plan !== null && (page.plan.notes.length > 0 || page.plan.missing_apps.length > 0)
            title: "Good to know"
        }

        Repeater {
            model: page.plan ? page.plan.notes : []
            delegate: Kirigami.InlineMessage {
                required property string modelData
                Layout.fillWidth: true
                Layout.maximumWidth: Kirigami.Units.gridUnit * 30
                Layout.alignment: Qt.AlignHCenter
                Layout.bottomMargin: Kirigami.Units.smallSpacing
                visible: true
                type: modelData.indexOf("does not exist") >= 0 || modelData.indexOf("log in once") >= 0
                    ? Kirigami.MessageType.Warning : Kirigami.MessageType.Information
                text: modelData
            }
        }

        FormCard.FormCard {
            visible: page.plan !== null && page.plan.missing_apps.length > 0

            FormCard.FormDelegateCollapsible {
                text: page.plan ? page.plan.missing_apps.length + " launchers will not work here" : ""
                description: "Their applications are not installed on this system."

                Repeater {
                    model: page.plan ? page.plan.missing_apps : []
                    delegate: FormCard.FormTextDelegate {
                        required property var modelData
                        text: modelData.app
                        description: modelData.reason + "\nUsed in: " + modelData.places.join(", ")
                    }
                }
            }
        }

        FormCard.FormSectionText {
            visible: page.plan !== null && !page.plan.empty
            text: "Restoring replaces your panels and restarts the Plasma shell. Every file it changes is backed up first."
        }
      }
    }

    Kirigami.PromptDialog {
        id: confirm
        title: "Restore now?"
        subtitle: "Keepsake stops the Plasma shell while it writes, so panels and the desktop disappear for a moment."
        standardButtons: Kirigami.Dialog.Ok | Kirigami.Dialog.Cancel
        onAccepted: {
            page.phase = "restoring"
            backend.restore()
        }
    }
}
