import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import org.kde.kirigamiaddons.formcard as FormCard

// The backups Keepsake makes by itself before it changes anything. One row for each restore
// and layout change, however often it was undone and brought back since: a click goes back to
// the state the row names.
FormCard.FormCardPage {
    id: page

    topPadding: Sizes.pageTop

    title: i18n("Automatic backups")
    // The way back in front of the title, where Kirigami has it. Its own arrow needs the overview
    // to stay on the page stack, which has a single page everywhere else.
    titleDelegate: RowLayout {
        spacing: Kirigami.Units.smallSpacing
        QQC2.ToolButton {
            text: i18n("Back")
            icon.name: mirrored ? "go-previous-symbolic-rtl" : "go-previous-symbolic"
            display: QQC2.AbstractButton.IconOnly
            QQC2.ToolTip.text: text
            QQC2.ToolTip.visible: hovered
            QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
            onClicked: root.show("general")
        }
        Kirigami.Heading {
            Layout.fillWidth: true
            text: page.title
            maximumLineCount: 1
            elide: Text.ElideRight
            textFormat: Text.PlainText
        }
    }

    readonly property var restores: backend.restores()

    CardHeader {
        title: i18n("Made before every change")
    }
    Card {
        Repeater {
            model: page.restores
            delegate: FormCard.FormButtonDelegate {
                required property var modelData
                icon.name: "document-revert"
                text: modelData.title
                // Which restore it was: the file it came from, then what it changed.
                description: [origin, summary].filter(s => s).join("\n")
                readonly property string origin: modelData.file
                    ? i18nc("%1 is a file name, %2 a date and time", "Restored from %1, saved %2", modelData.file, modelData.saved) : ""
                readonly property string summary: [
                    modelData.stopped && !modelData.undone ? i18nc("state of a restore", "Stopped part-way") : "",
                    modelData.areas.join(", "),
                    i18np("%1 file changed", "%1 files changed", modelData.changed),
                    modelData.added > 0 ? i18np("%1 file added", "%1 files added", modelData.added) : ""
                ].filter(s => s).join(" · ")
                onClicked: root.askUndo(modelData.folder)
            }
        }
        ExternalRow {
            icon.name: "folder-open"
            text: i18n("Open automatic backups folder")
            description: backend.backupsFolder
            onClicked: backend.openBackups()
        }
    }
}
