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
    readonly property var onlyInBase: root.comparing ? root.plan.base.store.map(s => s.name) : []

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
        visible: page.bundled.length > 0 && !root.comparing
        title: "Install from the backup"
    }
    FormCard.FormCard {
        visible: page.bundled.length > 0 && !root.comparing
        Repeater {
            model: page.bundled
            delegate: FormCard.FormCheckDelegate {
                required property var modelData
                text: modelData.name
                description: {
                    let lines = [modelData.kind + ", " + root.count(modelData.files, "file")]
                    if (modelData.installer) {
                        lines.push("Then runs its installer: " + modelData.installer.join(" "))
                    } else if (modelData.executables) {
                        lines.push("Contains code")
                    }
                    return lines.join("\n")
                }
                checked: root.installs[modelData.index] === true
                onToggled: root.setInstall(modelData.index, checked)
            }
        }
    }

    FormCard.FormHeader {
        visible: page.missing.length > 0 || (root.comparing && page.bundled.length > 0)
        title: root.comparing ? "Only in this backup" : "Install from the KDE Store"
    }
    FormCard.FormCard {
        visible: page.missing.length > 0 || (root.comparing && page.bundled.length > 0)
        Repeater {
            // Comparing, nothing is installed: entries only in this backup are just listed.
            model: root.comparing ? page.bundled.concat(page.missing) : page.missing
            delegate: FormCard.FormButtonDelegate {
                required property var modelData
                text: modelData.name
                description: modelData.kind + (modelData.reason ? "; " + modelData.reason : "")
                icon.name: root.comparing ? "" : "plasmadiscover"
                onClicked: if (!root.comparing) backend.showInDiscover(modelData.index)
            }
        }
    }

    FormCard.FormHeader {
        visible: page.onlyInBase.length > 0
        title: "Only in " + (root.comparing ? root.plan.base.file : "")
    }
    FormCard.FormCard {
        visible: page.onlyInBase.length > 0
        Repeater {
            model: page.onlyInBase
            delegate: FormCard.FormTextDelegate {
                required property var modelData
                text: modelData
            }
        }
    }

    FormCard.FormHeader {
        visible: page.present.length > 0
        title: root.comparing ? "In both backups" : "Already installed here"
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
