import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.kirigamiaddons.formcard as FormCard

// All restores and layout changes made on this system: one row each, however often it was
// undone and brought back since.
FormCard.FormCardPage {
    id: page

    title: "All restores"
    actions: [
        Kirigami.Action {
            text: "Back"
            icon.name: "go-previous"
            onTriggered: root.show("general")
        }
    ]

    readonly property var restores: backend.restores()

    FormCard.FormHeader {
        title: "Undo one, or bring it back"
    }
    FormCard.FormCard {
        Repeater {
            model: page.restores
            delegate: FormCard.FormButtonDelegate {
                required property var modelData
                icon.name: modelData.undone ? "edit-redo" : "edit-undo"
                text: modelData.title
                description: (modelData.undone ? "Undone" : modelData.stopped ? "Stopped part-way" : "In effect")
                    + " · changed " + root.count(modelData.changed, "file")
                    + (modelData.added > 0 ? ", added " + modelData.added : "")
                onClicked: root.askUndo(modelData.folder)
            }
        }
        FormCard.FormButtonDelegate {
            icon.name: "folder-open"
            text: "Open the folder with all backups"
            onClicked: backend.openBackups()
        }
    }
    FormCard.FormSectionText {
        text: "Each is undone from its own backup. If later ones have changed the same files, the question before the undo says so."
    }
}
