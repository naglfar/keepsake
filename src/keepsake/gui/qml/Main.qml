import QtQuick
import QtQuick.Dialogs
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

// One browser for two sources: "this system" (what is set now, and saving it) and an
// opened backup (what a restore would change here). The sidebar picks a page; the source
// decides what the pages show and which actions there are.
Kirigami.ApplicationWindow {
    id: root

    title: plan ? "Keepsake — " + plan.file : "Keepsake"
    width: Kirigami.Units.gridUnit * 56
    height: Kirigami.Units.gridUnit * 38
    minimumWidth: Kirigami.Units.gridUnit * 26
    minimumHeight: Kirigami.Units.gridUnit * 22

    property var system: null
    property var plan: null
    property bool opening: false
    property bool saving: false
    property string current: "general"
    property string searchText: ""
    // Only what the user changed (and what cannot be compared), or everything.
    property bool showAll: false
    property var choices: ({})
    property var restored: ({})

    readonly property bool backupMode: plan !== null

    // Closing mid-restore would end up with the Plasma shell stopped and files half written.
    onClosing: close => {
        if (restoring) {
            close.accepted = false
            showPassiveNotification("Restore is in progress: stopping now could leave your system in a broken state.", "long")
        }
    }
    // The open backup against another one instead of this system: only to look at.
    readonly property bool comparing: plan !== null && plan.base !== undefined
    // While reading, opening, saving or restoring, the window shows only that: navigating
    // the old state in the meantime would be confusing.
    readonly property bool blocked: system === null || opening || saving || restoring
    property bool restoring: false
    readonly property var categories: system ? system.categories : backend.categories
    readonly property int undecided: plan && !comparing
        ? plan.decisions.filter(d => isRestored(d.category) && !(d.index in choices)).length : 0
    readonly property bool anythingToRestore: plan !== null && !plan.empty
        && categories.some(c => isRestored(c.id) && changeCount(c.id) + fileCount(c.id) > 0)

    // -- what the pages share -----------------------------------------------------------

    // "1 setting", "3 settings".
    function count(n, word) {
        return n + " " + (n === 1 ? word : word + "s")
    }

    // A category's or an application's settings, for the overview: how many, and how many
    // of them you changed.
    function settingsSummary(category) {
        if (category.keys === 0) {
            return backupMode ? "No settings in this backup" : "No settings yet"
        }
        return category.changed + " changed by you, of " + count(category.keys, "setting")
    }

    function isRestored(id) {
        return restored[id] !== false
    }

    function setRestored(id, on) {
        const next = Object.assign({}, restored)
        next[id] = on
        restored = next
        backend.setCategoryRestored(id, on)
    }

    function choose(index, choice) {
        backend.setDecision(index, choice)
        const next = Object.assign({}, choices)
        next[index] = choice
        choices = next
    }

    // Settings a restore would change in a category (keys and favourites), and files.
    function changeCount(id) {
        if (!plan) {
            return 0
        }
        let count = 0
        for (const c of plan.config) {
            if (c.category === id) {
                count += c.changes.length
            }
        }
        if (id === "favourites" && plan.favourites) {
            count += plan.favourites.add.length + plan.favourites.remove.length
        }
        return count
    }

    // The rows a restore shows in a category (rowsFor without a search), only counted: the
    // sidebar asks for every category whenever the plan or a switch changes.
    function shownCount(id) {
        if (!plan) {
            return 0
        }
        let count = 0
        for (const c of plan.config) {
            if (c.category === id) {
                count += c.changes.filter(k => !hidden(k.origin)).length
            }
        }
        if (id === "favourites" && plan.favourites) {
            count += plan.favourites.add.length + plan.favourites.remove.length
        }
        return count
    }

    function fileCount(id) {
        let count = 0
        for (const d of (plan ? plan.data : [])) {
            if (d.category === id) {
                count += d.new + d.changed + (d.removed || 0)
            }
        }
        return count
    }

    // The rows of a category, as on this system or as a restore would change them,
    // filtered by the search. Shared by the category page and the sidebar's counts.
    function hidden(origin) {
        return !showAll && (origin === "default" || origin === "derived")
    }

    function rowsFor(id, ignoreSearch) {
        const needle = ignoreSearch ? "" : searchText.toLowerCase()
        const hit = (...parts) => !needle || parts.join(" ").toLowerCase().indexOf(needle) >= 0
        const items = []
        if (plan) {
            for (const c of plan.config.filter(c => c.category === id)) {
                for (const k of c.changes) {
                    const group = k.group.join("][")
                    const key = k.key + (k.locale ? "[" + k.locale + "]" : "")
                    if (!hidden(k.origin) && hit(key, k.label || "", k.to, k.from, k.toText || "", k.fromText || "", group)) {
                        const brief = v => c.file === "kglobalshortcutsrc" && v ? v.split(",")[0] : v
                        items.push({ section: c.file + "  [" + group + "]", key: k.label || key, raw: key, where: k.where || "", value: k.toText || brief(k.to), old: k.fromText || brief(k.from), diff: true, origin: k.origin, note: k.note })
                    }
                }
            }
            if (id === "favourites" && plan.favourites) {
                for (const f of plan.favourites.add) {
                    if (hit(f.resource)) {
                        items.push({ section: "Favourites", key: f.resource, value: "added", diff: false, origin: "changed", note: "" })
                    }
                }
                for (const f of plan.favourites.remove) {
                    if (hit(f.resource)) {
                        items.push({ section: "Favourites", key: f.resource, value: "removed", diff: false, origin: "changed", note: "" })
                    }
                }
            }
        } else if (system) {
            for (const e of backend.systemEntries(id).keys) {
                if (!hidden(e.origin) && hit(e.key, e.label || "", e.value, e.valueText || "", e.group)) {
                    items.push({ section: e.file + "  [" + e.group + "]", key: e.label || e.key, raw: e.key, where: e.where || "", value: e.valueText || e.value, diff: false, origin: e.origin, note: e.note })
                }
            }
            if (id === "favourites") {
                for (const app of system.favourites) {
                    if (hit(app)) {
                        items.push({ section: "Favourites", key: app, value: "", diff: false, origin: "changed", note: "" })
                    }
                }
            }
        }
        return items
    }

    function decisionsIn(id) {
        // Comparing, the differing defaults are only shown: nothing to decide.
        return plan && !comparing ? plan.decisions.filter(d => d.category === id && !(d.index in choices)).length : 0
    }

    function show(id) {
        current = id
        let page = categoryPage
        if (id === "general") {
            page = generalPage
        } else if (id === "store") {
            page = storePage
        }
        pageStack.clear()
        pageStack.push(page, id === "general" || id === "store" ? {} : { categoryId: id })
    }

    function wait() {
        pageStack.clear()
        pageStack.push(busyPage)
    }

    function openBackup(file) {
        opening = true
        wait()
        backend.openArchive(file)
    }

    function save(file, chosen, bundle) {
        saving = true
        wait()
        backend.save(file, chosen, bundle)
    }

    function compareWith(file) {
        opening = true
        wait()
        backend.compareWith(file)
    }

    function stopComparing() {
        opening = true
        wait()
        backend.stopComparing()
    }

    function closeBackup() {
        backend.closeArchive()
        plan = null
        choices = {}
        restored = {}
        show(current)
    }

    function finishRestore() {
        backend.closeArchive()
        plan = null
        choices = {}
        restored = {}
        system = null
        current = "general"
        wait()
        backend.loadSystem()
    }

    readonly property list<Kirigami.Action> pageActions: [
        Kirigami.Action {
            text: "Save a backup…"
            icon.name: "document-save"
            visible: !root.backupMode
            enabled: !root.blocked
            onTriggered: saveDialog.open()
        },
        Kirigami.Action {
            text: "Open a backup…"
            icon.name: "document-open"
            visible: !root.backupMode
            enabled: !root.blocked
            onTriggered: openDialog.open()
        },
        Kirigami.Action {
            text: "Compare with…"
            icon.name: "document-compare"
            visible: root.backupMode && !root.comparing
            enabled: !root.blocked
            tooltip: "Show what differs from another backup instead of this system"
            onTriggered: compareDialog.open()
        },
        Kirigami.Action {
            text: "Stop comparing"
            icon.name: "go-previous"
            visible: root.comparing
            enabled: !root.blocked
            onTriggered: root.stopComparing()
        },
        Kirigami.Action {
            text: "Restore…"
            icon.name: "document-revert"
            visible: root.backupMode && !root.comparing
            enabled: root.anythingToRestore && root.undecided === 0 && !root.blocked
            tooltip: root.undecided > 0 ? "Decide on the changed defaults first" : ""
            onTriggered: confirm.open()
        },
        Kirigami.Action {
            text: "Close backup"
            icon.name: "window-close"
            visible: root.backupMode
            enabled: !root.blocked
            onTriggered: root.closeBackup()
        }
    ]

    // -- window -------------------------------------------------------------------------

    globalDrawer: Sidebar {}

    pageStack.columnView.columnResizeMode: Kirigami.ColumnView.SingleColumn
    pageStack.globalToolBar.style: Kirigami.ApplicationHeaderStyle.ToolBar
    pageStack.globalToolBar.showNavigationButtons: Kirigami.ApplicationHeaderStyle.NoNavigationButtons
    pageStack.initialPage: busyPage

    Component.onCompleted: backend.loadSystem()

    Connections {
        target: backend
        function onSystemReady(view) {
            root.system = view
            root.show(root.current)
        }
        function onPlanReady(view) {
            root.opening = false
            root.plan = view
            root.choices = {}
            root.restored = {}
            root.show("general")
        }
        function onSaved(path, size) {
            root.saving = false
            root.show(root.current)
            root.showPassiveNotification("Saved " + path + " (" + size + ")", "long")
        }
        function onRestored(report) {
            root.restoring = false
            root.pageStack.clear()
            root.pageStack.push(Qt.resolvedUrl("ResultPage.qml"), { result: report, plan: root.plan })
        }
        function onFailed(message) {
            const wasBlocked = root.opening || root.saving || root.restoring
            root.opening = root.saving = root.restoring = false
            if (wasBlocked && root.system !== null) {
                root.show(root.current)
            }
            root.showPassiveNotification(message, "long")
        }
    }

    Component {
        id: generalPage
        GeneralPage {}
    }

    Component {
        id: categoryPage
        CategoryPage {}
    }

    Component {
        id: storePage
        StorePage {}
    }

    // While Keepsake works: the keepsake box over what is being done and how far it got.
    component BusyView: ColumnLayout {
        property alias text: placeholder.text
        property alias explanation: placeholder.explanation
        property alias determinate: placeholder.determinate

        anchors.centerIn: parent
        width: Math.min(parent.width - Kirigami.Units.gridUnit * 4, Kirigami.Units.gridUnit * 22)
        spacing: Kirigami.Units.largeSpacing

        Image {
            readonly property int side: Math.min(Kirigami.Units.gridUnit * 12, parent.width)
            Layout.alignment: Qt.AlignHCenter
            Layout.preferredWidth: side
            Layout.preferredHeight: side
            source: Qt.resolvedUrl("../icons/keepsake-isometric.svg")
            sourceSize.width: side
            sourceSize.height: side
            fillMode: Image.PreserveAspectFit
            smooth: true
        }
        Kirigami.LoadingPlaceholder {
            id: placeholder
            Layout.fillWidth: true
            determinate: backend.fraction >= 0
            progressBar.to: 1  // the backend counts from 0 to 1
            progressBar.value: Math.max(0, backend.fraction)
        }
    }

    // Reading this system, opening a backup, saving: one page that only shows what is
    // being done, with the sidebar disabled.
    Component {
        id: busyPage
        Kirigami.Page {
            objectName: "busy"
            title: root.opening ? (backend.step || "Opening the backup") : (root.saving ? "Saving a backup" : "Keepsake")

            BusyView {
                text: (backend.busy ? backend.step : "Reading your settings") + "…"
            }
        }
    }

    Component {
        id: restoringPage
        Kirigami.Page {
            objectName: "restoring"
            title: "Restoring"

            BusyView {
                determinate: true
                text: backend.step + "…"
                explanation: "Panels and the desktop disappear for a moment while they are restored."
            }
        }
    }

    SaveDialog {
        id: saveDialog
    }

    Kirigami.PromptDialog {
        id: confirm
        title: "Restore now?"
        subtitle: (root.plan && root.plan.version === "newer"
                ? "This backup comes from a newer Plasma than this system; some settings may not come back as saved. "
                : "")
            + "Keepsake stops the Plasma shell while it writes, so panels and the desktop disappear for a moment. Every file it changes is backed up first."
        standardButtons: Kirigami.Dialog.Ok | Kirigami.Dialog.Cancel
        onAccepted: {
            root.restoring = true
            root.pageStack.clear()
            root.pageStack.push(restoringPage)
            backend.restore()
        }
    }

    FileDialog {
        id: openDialog
        title: "Open backup"
        fileMode: FileDialog.OpenFile
        currentFolder: backend.lastSave ? "file://" + backend.lastSave.folder : ""
        nameFilters: ["Keepsake backups (*.keepsake.tar.gz)", "All files (*)"]
        onAccepted: root.openBackup(selectedFile.toString())
    }

    FileDialog {
        id: compareDialog
        title: "Compare with backup"
        fileMode: FileDialog.OpenFile
        currentFolder: openDialog.currentFolder
        nameFilters: openDialog.nameFilters
        onAccepted: root.compareWith(selectedFile.toString())
    }
}
