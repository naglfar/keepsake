import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami

// Built like Discover's drawer: a search field on top, then entries with badges. Fixed
// open on wide windows, a drawer on narrow ones.
Kirigami.GlobalDrawer {
    id: drawer

    readonly property var icons: ({
        "appearance": "preferences-desktop-theme-global",
        "window-management": "preferences-system-windows",
        "shortcuts": "preferences-desktop-keyboard-shortcut",
        "panels": "preferences-desktop-plasma",
        "favorites": "bookmarks",
        "input": "preferences-desktop-keyboard",
        "session": "plasma-search",
        "power": "preferences-system-power-management",
        "notifications": "preferences-desktop-notification",
        "dolphin": "system-file-manager",
        "konsole": "utilities-terminal",
        "kate": "kate",
        "kwrite": "accessories-text-editor",
        "okular": "okular",
        "gwenview": "gwenview",
        "spectacle": "spectacle",
        "ark": "ark"
    })

    // Applications that are installed or have settings here; with a backup open, those
    // a restore would change.
    readonly property var apps: root.categories.filter(c => c.section === "applications"
        && (root.backupMode ? root.changeCount(c.id) + root.fileCount(c.id) > 0
                            : (c.installed || c.keys > 0 || c.files > 0)))

    Component {
        id: categoryEntry

        Entry {
            required property var modelData
            readonly property int open: root.decisionsIn(modelData.id)
            readonly property int found: drawer.matches[modelData.id] || 0
            readonly property int total: root.backupMode ? root.entryCount(modelData.id) : 0
            // How many of them a restore brings.
            readonly property int taken: root.isRestored(modelData.id) ? total - root.keptFiles(modelData.id).length : 0
            // Left out by Keepsake; what users leave out themselves needs no warning.
            readonly property bool leftOut: root.leftOutText(modelData.id) !== "" && !root.isRestored(modelData.id)

            Layout.fillWidth: true
            text: modelData.title
            icon.name: drawer.icons[modelData.id] || "configure"
            highlighted: root.current === modelData.id
            dimmed: root.searchText ? found === 0
                : root.backupMode && (!root.isRestored(modelData.id) || total === 0)
            badge: {
                if (root.searchText) {
                    return found > 0 ? String(found) : ""
                }
                if (root.backupMode) {
                    if (open > 0) {
                        return "?"
                    }
                    if (total === 0 || !root.isRestored(modelData.id) && !leftOut) {
                        return ""
                    }
                    return taken < total ? i18nc("%1 of %2 changes are restored", "%1/%2", taken, total) : String(total)
                }
                return modelData.changed > 0 ? String(modelData.changed) : ""
            }
            badgeType: root.searchText || !root.backupMode ? Kirigami.MessageType.Information
                : open > 0 ? Kirigami.MessageType.Error
                : taken < total ? Kirigami.MessageType.Warning : Kirigami.MessageType.Information
            onClicked: root.show(modelData.id)
        }
    }

    // Matches of the search per category, computed only while searching.
    readonly property var matches: {
        if (!root.searchText) {
            return {}
        }
        const result = {}
        for (const c of root.categories) {
            result[c.id] = root.rowsFor(c.id).length
        }
        return result
    }

    component Entry: QQC2.ItemDelegate {
        id: entry

        property string subtitle
        property string badge
        property int badgeType: Kirigami.MessageType.Information
        property bool dimmed: false

        Layout.fillWidth: true
        opacity: dimmed ? 0.55 : 1

        // Some languages and large fonts need more room than there is.
        QQC2.ToolTip.visible: hovered && (titleLabel.truncated || subtitleLabel.truncated)
        QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
        QQC2.ToolTip.text: [titleLabel.truncated ? text : "", subtitleLabel.truncated ? subtitle : ""]
            .filter(s => s).join("\n")

        contentItem: RowLayout {
            spacing: Kirigami.Units.largeSpacing

            Kirigami.Icon {
                source: entry.icon.name
                selected: entry.highlighted || entry.pressed
                Layout.preferredWidth: entry.subtitle ? Kirigami.Units.iconSizes.medium : Kirigami.Units.iconSizes.smallMedium
                Layout.preferredHeight: Layout.preferredWidth
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 0
                QQC2.Label {
                    id: titleLabel
                    Layout.fillWidth: true
                    text: entry.text
                    elide: Text.ElideRight
                    color: entry.highlighted ? Kirigami.Theme.highlightedTextColor : Kirigami.Theme.textColor
                }
                QQC2.Label {
                    id: subtitleLabel
                    Layout.fillWidth: true
                    visible: entry.subtitle !== ""
                    text: entry.subtitle
                    elide: Text.ElideRight
                    font: backend.smallFont || Kirigami.Theme.smallFont
                    opacity: 0.7
                    color: entry.highlighted ? Kirigami.Theme.highlightedTextColor : Kirigami.Theme.textColor
                }
            }
            CountBadge {
                visible: entry.badge !== ""
                text: entry.badge
                type: entry.badgeType
            }
        }
        onClicked: {
            if (!root.wideScreen) {
                drawer.close()
            }
        }
    }

    modal: !root.wideScreen
    drawerOpen: root.wideScreen
    // Kirigami closes the drawer when the window gets narrow, which ends the binding above.
    onModalChanged: drawerOpen = !modal
    enabled: !root.blocked
    preferredSize: Kirigami.Units.gridUnit * 15
    padding: 0
    topPadding: undefined
    leftPadding: undefined
    rightPadding: undefined
    bottomPadding: undefined
    verticalPadding: undefined
    horizontalPadding: undefined

    header: Kirigami.AbstractApplicationHeader {
        contentItem: Kirigami.SearchField {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.margins: Kirigami.Units.smallSpacing
            enabled: !root.blocked
            placeholderText: root.comparing ? i18n("Search the differences…")
                : root.backupMode ? i18n("Search the changes…") : i18n("Search settings…")
            // Searched once typing pauses: each search goes through every category.
            onTextChanged: searchDelay.restart()

            Timer {
                id: searchDelay
                interval: 200
                onTriggered: root.searchText = parent.text
            }
        }
    }

    topContent: [
        Entry {
            // The source: this system, or the opened backup.
            text: root.backupMode ? root.plan.file : i18n("This system")
            subtitle: root.comparing
                ? i18nc("%1 is a file name", "Compared with %1", root.plan.base.file)
                : root.backupMode
                ? root.plan.archive.when.slice(0, 10)
                    + (root.plan.archive.plasma ? " · Plasma " + root.plan.archive.plasma : "")
                : (root.system ? "Plasma " + root.system.plasma : root.readFailed ? "" : i18n("Reading…"))
            icon.name: root.comparing ? "document-compare" : root.backupMode ? "document-revert" : "computer"
            highlighted: root.current === "general" || root.current === "restores"
            badge: root.backupMode && root.undecided > 0 ? String(root.undecided) : ""
            badgeType: Kirigami.MessageType.Error
            onClicked: root.show("general")
        },
        Entry {
            visible: !root.backupMode
            text: i18n("About Keepsake")
            icon.name: "help-about"
            highlighted: root.current === "about"
            onClicked: root.show("about")
        },
        Kirigami.Separator {
            Layout.fillWidth: true
            Layout.topMargin: Kirigami.Units.smallSpacing
            Layout.bottomMargin: Kirigami.Units.smallSpacing
            Layout.leftMargin: Kirigami.Units.largeSpacing
            Layout.rightMargin: Kirigami.Units.largeSpacing
        },
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: false
            spacing: 0

            Repeater {
                model: root.categories.filter(c => (c.section || "plasma") === "plasma")
                delegate: categoryEntry
            }
        },
        Kirigami.ListSectionHeader {
            Layout.fillWidth: true
            visible: drawer.apps.length > 0
            text: i18n("Applications")
        },
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: false  // a layout fills by default: without apps it pushed the KDE Store down
            spacing: 0

            Repeater {
                model: drawer.apps
                delegate: categoryEntry
            }
        },
        Kirigami.Separator {
            Layout.fillWidth: true
            Layout.topMargin: Kirigami.Units.smallSpacing
            Layout.bottomMargin: Kirigami.Units.smallSpacing
            Layout.leftMargin: Kirigami.Units.largeSpacing
            Layout.rightMargin: Kirigami.Units.largeSpacing
        },
        Entry {
            readonly property int missing: root.plan ? root.plan.store.filter(e => e.status !== "installed").length : 0
            text: i18n("KDE Store")
            icon.name: "get-hot-new-stuff"
            highlighted: root.current === "store"
            badge: root.backupMode ? (missing > 0 ? String(missing) : "")
                : (root.system && root.system.store.length > 0 ? String(root.system.store.length) : "")
            onClicked: root.show("store")
        }
    ]
}
