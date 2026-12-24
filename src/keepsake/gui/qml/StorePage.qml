import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import org.kde.kirigamiaddons.formcard as FormCard

// Things installed from the KDE Store: on this system, or what a backup has of them.
FormCard.FormCardPage {
    id: page

    title: i18n("KDE Store")
    actions: root.pageActions

    readonly property var bundled: root.plan ? root.plan.store.filter(e => e.status === "bundled") : []
    readonly property var missing: root.plan ? root.plan.store.filter(e => e.status === "missing") : []
    readonly property var present: root.plan ? root.plan.store.filter(e => e.status === "installed") : []
    readonly property var onlyInBase: root.comparing ? root.plan.base.store.map(s => s.name) : []

    readonly property var here: root.system && !root.backupMode ? root.system.store : []

    Kirigami.PlaceholderMessage {
        visible: page.here.length + page.bundled.length + page.missing.length + page.present.length + page.onlyInBase.length === 0
        Layout.fillWidth: true
        Layout.topMargin: Kirigami.Units.gridUnit * 2
        icon.name: "get-hot-new-stuff"
        text: root.comparing ? i18n("Nothing from the KDE Store in either backup")
            : root.backupMode ? i18n("Nothing from the KDE Store in this backup")
            : i18n("Nothing installed from the KDE Store")
    }

    // -- this system --------------------------------------------------------------------

    FormCard.FormHeader {
        visible: page.here.length > 0
        title: i18n("Installed from the KDE Store")
    }
    FormCard.FormCard {
        visible: page.here.length > 0
        Repeater {
            model: page.here
            delegate: FormCard.FormTextDelegate {
                required property var modelData
                text: modelData.name
                description: modelData.version
                    ? i18nc("%1 is a kind of thing, such as Icon theme", "%1, version %2", modelData.kind, modelData.version)
                    : modelData.kind
            }
        }
    }
    FormCard.FormSectionText {
        visible: page.here.length > 0
        text: i18n("For these, a backup only contains links to the KDE Store. You can include the files when saving.")
    }

    // -- an opened backup ---------------------------------------------------------------

    FormCard.FormHeader {
        visible: page.bundled.length > 0 && !root.comparing
        title: i18n("Install from the backup")
    }
    FormCard.FormCard {
        visible: page.bundled.length > 0 && !root.comparing
        Repeater {
            model: page.bundled
            delegate: FormCard.FormCheckDelegate {
                required property var modelData
                text: modelData.name
                description: {
                    let lines = [i18ncp("%2 is a kind of thing, such as Icon theme",
                                        "%2, %1 file", "%2, %1 files", modelData.files, modelData.kind)]
                    if (modelData.installer) {
                        lines.push(i18n("Then runs its installer: %1", modelData.installer.join(" ")))
                    } else if (modelData.executables) {
                        lines.push(i18n("Contains code"))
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
        title: root.comparing ? i18n("Only in this backup") : i18n("Install from the KDE Store")
    }
    FormCard.FormCard {
        visible: page.missing.length > 0 || (root.comparing && page.bundled.length > 0)
        Repeater {
            // Comparing, nothing is installed: entries only in this backup are just listed.
            model: root.comparing ? page.bundled.concat(page.missing) : page.missing
            delegate: ExternalRow {
                required property var modelData
                text: modelData.name
                description: [modelData.kind, modelData.reason].filter(s => s).join("; ")
                icon.name: root.comparing ? "" : "plasmadiscover"
                trailingLogo.visible: !root.comparing
                onClicked: if (!root.comparing) backend.showInDiscover(modelData.index)
            }
        }
    }

    FormCard.FormHeader {
        visible: page.onlyInBase.length > 0
        title: root.comparing ? i18nc("%1 is a file name", "Only in %1", root.plan.base.file) : ""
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
        title: root.comparing ? i18n("In both backups") : i18n("Already installed here")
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
