import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami

// Built like Discover's drawer: a search field on top, then entries with badges. Fixed
// open on wide windows, a drawer on narrow ones and once its edge has been dragged far enough
// to the left.
Kirigami.GlobalDrawer {
    id: drawer

    readonly property var icons: ({
        "appearance": "preferences-desktop-theme-global",
        "window-management": "preferences-system-windows",
        "shortcuts": "preferences-desktop-keyboard-shortcut",
        "panels": "preferences-desktop-plasma",
        "favorites": "bookmarks",
        "input": "preferences-desktop-keyboard",
        "search": "plasma-search",
        "power": "preferences-system-power-management",
        "notifications": "preferences-desktop-notification",
        "region": "preferences-desktop-locale",
        "programs": "preferences-desktop-default-applications",
        "other": "preferences-other",
        "dolphin": "system-file-manager",
        "konsole": "utilities-terminal",
        "kate": "kate",
        "kwrite": "accessories-text-editor",
        "okular": "okular",
        "gwenview": "gwenview",
        "spectacle": "spectacle",
        "ark": "ark",
        "system-monitor": "utilities-system-monitor",
        "kid3": "kid3",
        "konqueror": "konqueror",
        "krusader": "krusader_user",
        "tellico": "tellico",
        "other-applications": "applications-other"
    })

    // Applications that are installed or have settings here; with a backup open, those
    // a restore would change.
    readonly property var apps: root.categories.filter(c => c.section === "applications"
        && (root.backupMode ? root.changeCount(c.id) + root.fileCount(c.id) + root.leftSettings(c.id) > 0
                            : (c.installed || c.keys > 0 || c.files > 0)))

    Component {
        id: categoryEntry

        Entry {
            required property var modelData
            readonly property int open: root.decisionsIn(modelData.id)
            readonly property int found: drawer.matches[modelData.id] || 0
            readonly property int total: root.entryCount(modelData.id)
            // How many of them a restore brings.
            readonly property int taken: root.isRestored(modelData.id) 
                ? total - root.keptFiles(modelData.id).length - root.leftSettings(modelData.id) : 0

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
                    if (total === 0 || !root.isRestored(modelData.id) && !root.isLeftOut(modelData.id)) {
                        return ""
                    }
                    return taken < total ? i18nc("%1 of %2 changes are restored", "%1/%2", taken, total) : String(total)
                }
                return total > 0 ? String(total) : ""
            }
            badgeType: root.searchText || !root.backupMode ? Kirigami.MessageType.Information
                : root.markOf(modelData.id)
            about: badge !== "" && !root.searchText ? root.summary(modelData.id) : ""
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
        // What the badge counts, for the tooltip.
        property string about
        // Shown at the right end.
        property alias extra: content.data

        Layout.fillWidth: true
        opacity: dimmed ? 0.55 : 1

        // Some languages and large fonts need more room than there is.
        QQC2.ToolTip.visible: hovered && QQC2.ToolTip.text !== ""
        QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
        QQC2.ToolTip.text: [titleLabel.truncated ? text : "", subtitleLabel.truncated ? subtitle : "", about]
            .filter(s => s).join("\n")

        contentItem: RowLayout {
            id: content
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
            if (drawer.modal) {
                drawer.close()
            }
        }
    }

    // Dragged away in a wide window. It then opens over the page, as in a narrow one.
    property bool folded: false

    minimumSize: Kirigami.Units.gridUnit * 11
    maximumSize: Math.max(minimumSize, Math.min(Kirigami.Units.gridUnit * 25, modal ? root.width * 0.8 :
        root.width - Kirigami.Units.gridUnit * 28))  // leaves room for the page

    // The edge to drag. Kirigami has one (interactiveResizeEnabled), but it is part of the
    // sidebar and lets go of the mouse when that goes away, so it could not be dragged back.
    readonly property MouseArea edgeHandle: MouseArea {
        property real startX
        property real startWidth

        parent: root.QQC2.Overlay.overlay.parent
        z: 999
        x: drawer.width - width / 2
        width: Kirigami.Units.smallSpacing * 2
        height: parent.height
        visible: drawer.enabled && (!drawer.modal || pressed)
        cursorShape: Qt.SplitHCursor
        preventStealing: true

        onPressed: mouse => {
            startX = mapToItem(null, mouse.x, 0).x
            startWidth = drawer.width
        }
        onPositionChanged: mouse => {
            const size = startWidth + mapToItem(null, mouse.x, 0).x - startX
            // Well below the smallest size, and a little more to come back, so that it does not
            // flicker in between.
            drawer.folded = size < Kirigami.Units.gridUnit * (drawer.folded ? 8 : 7)
            drawer.preferredSize = drawer.folded ? startWidth
                : Math.max(drawer.minimumSize, Math.min(size, drawer.maximumSize))
        }
    }

    modal: !root.wideScreen || folded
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
        contentItem: RowLayout {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.margins: Kirigami.Units.smallSpacing
            spacing: Kirigami.Units.smallSpacing

            Kirigami.SearchField {
                Layout.fillWidth: true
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
            QQC2.ToolButton {
                visible: drawer.folded && root.wideScreen
                icon.name: "window-pin"
                display: QQC2.AbstractButton.IconOnly
                text: i18n("Keep the sidebar open")
                onClicked: drawer.folded = false
                QQC2.ToolTip.visible: hovered
                QQC2.ToolTip.text: text
                QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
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

            extra: QQC2.ToolButton {
                Layout.rightMargin: -Kirigami.Units.smallSpacing  // its icon above the badges
                visible: !root.backupMode
                icon.name: "view-refresh"
                display: QQC2.AbstractButton.IconOnly
                text: i18n("Read the settings again")
                onClicked: {
                    if (drawer.modal) {
                        drawer.close()
                    }
                    root.refresh()
                }
                QQC2.ToolTip.visible: hovered
                QQC2.ToolTip.text: text
                QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
            }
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
        },
        Entry {
            readonly property int leftOut: root.added.total - root.added.taken
            text: i18n("Added files")
            icon.name: "document-multiple"
            highlighted: root.current === "added"
            badge: root.added.total === 0 ? ""
                : leftOut > 0 ? i18nc("%1 of %2 changes are restored", "%1/%2", root.added.taken, root.added.total)
                : String(root.added.total)
            badgeType: leftOut > 0 ? Kirigami.MessageType.Warning : Kirigami.MessageType.Information
            about: badge !== "" ? root.addedSummary : ""
            onClicked: root.show("added")
        }
    ]
}
