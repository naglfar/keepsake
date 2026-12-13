import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import org.kde.kirigamiaddons.formcard as FormCard

// Things installed from the KDE Store: on this system, or what a backup has of them.
FormCard.FormCardPage {
    id: page

    title: "KDE Store"
    actions: root.pageActions

    readonly property var bundled: root.plan ? root.plan.store.filter(e => e.status === "bundled") : []
    readonly property var missing: root.plan ? root.plan.store.filter(e => e.status === "missing") : []
    readonly property var present: root.plan ? root.plan.store.filter(e => e.status === "installed") : []

    // -- this system --------------------------------------------------------------------

    FormCard.FormHeader {
        visible: !root.backupMode
        title: "Installed from the store"
    }
    FormCard.FormCard {
        visible: !root.backupMode
        Repeater {
            model: root.system && !root.backupMode ? root.system.store : []
            delegate: FormCard.FormTextDelegate {
                required property var modelData
                text: modelData.name
                description: modelData.kind + (modelData.version ? ", version " + modelData.version : "")
            }
        }
    }
    FormCard.FormSectionText {
        visible: !root.backupMode
        text: "A backup notes these, or includes their files if you choose so when saving."
    }

    // -- an opened backup ---------------------------------------------------------------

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
                    let lines = [modelData.kind + ", " + modelData.files + (modelData.files === 1 ? " file" : " files")]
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

    FormCard.FormHeader {
        visible: page.present.length > 0
        title: "Already installed here"
    }
    FormCard.FormCard {
        visible: page.present.length > 0
        Repeater {
            model: page.present
            delegate: FormCard.FormTextDelegate {
                required property var modelData
                text: modelData.name
                description: modelData.kind
            }
        }
    }
}
