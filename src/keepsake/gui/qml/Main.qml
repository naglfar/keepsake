import QtQuick
import QtQuick.Dialogs
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

// One browser for two sources: "this system" (what is set now, and saving it) and an
// opened backup (what a restore would change here). The sidebar picks a page; the source
// decides what the pages show and which actions there are.
Kirigami.ApplicationWindow {
    id: root

    title: plan ? plan.file + " — Keepsake" : "Keepsake"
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
    // Store entries ticked to install from the backup, by index: kept here, as each page is
    // made anew when it is shown.
    property var installs: ({})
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
    // So does the result of a restore or an undo, until "Done" reads this system again:
    // the pages and the open backup's plan still show it as it was before.
    readonly property bool blocked: system === null || opening || saving || restoring || shownResult !== null
    // What the result page shows; null when there is none.
    property var shownResult: null
    property bool restoring: false
    // An undo runs as a restore does (shell stopped, files written), only named otherwise.
    property bool undoing: false
    // What undoing the chosen restore would change, for the confirmation.
    property var undoTarget: null
    readonly property var categories: system ? system.categories : backend.categories
    readonly property var openDecisions: plan && !comparing
        ? plan.decisions.filter(d => isRestored(d.category) && !(d.index in choices)) : []
    readonly property int undecided: openDecisions.length
    readonly property bool anythingToRestore: plan !== null && !plan.empty
        && categories.some(c => isRestored(c.id) && changeCount(c.id) + fileCount(c.id) > 0)

    // Themes the restored settings name that are not here, without categories left out.
    readonly property var missingDesigns: plan
        ? plan.missing_designs.filter(d => isRestored(d.category)) : []

    // -- what the pages share -----------------------------------------------------------

    // "1 setting", "3 settings".
    function count(n, word, words) {
        return n + " " + (n === 1 ? word : words || word + "s")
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

    // One answer for all that are still open; those decided one by one stay as they are.
    function chooseOpen(choice) {
        const open = openDecisions
        const next = Object.assign({}, choices)
        for (const decision of open) {
            backend.setDecision(decision.index, choice)
            next[decision.index] = choice
        }
        choices = next
        showPassiveNotification(count(open.length, "setting") + (choice === "keep" ? " stay" : " get")
            + (open.length === 1 ? "s" : "") + (choice === "keep" ? " as before" : " the new default")
            + ". You can still change each in its category.")
    }

    function setInstall(index, on) {
        backend.setInstall(index, on)
        const next = Object.assign({}, installs)
        next[index] = on
        installs = next
    }

    // What a restore changes in a category, from the backend: the rows of its page, how
    // many settings and files change, and how many rows only "Show all settings" shows.
    readonly property var noChanges: ({ rows: [], changes: 0, files: 0, quiet: 0 })
    function changesIn(id) {
        return (plan && plan.by_category[id]) || noChanges
    }

    function changeCount(id) {
        return changesIn(id).changes
    }

    function fileCount(id) {
        return changesIn(id).files
    }

    // The rows a restore shows in a category without a search, only counted.
    function shownCount(id) {
        const found = changesIn(id)
        return showAll ? found.rows.length : found.rows.length - found.quiet
    }

    // The rows of a category, as on this system or as a restore would change them, as
    // "Show all settings" and the search leave them.
    function rowsFor(id, ignoreSearch) {
        const needle = ignoreSearch ? "" : searchText.toLowerCase()
        const rows = plan ? changesIn(id).rows : system ? backend.systemEntries(id).rows : []
        return rows.filter(r => (showAll || !r.quiet) && (!needle || r.search.indexOf(needle) >= 0))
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
        } else if (id === "restores") {
            page = restoresPage
        }
        pageStack.clear()
        pageStack.push(page, page === categoryPage ? { categoryId: id } : {})
    }

    function wait() {
        pageStack.clear()
        pageStack.push(busyPage)
    }

    // Kirigami makes a dialog as wide as its text in one line, up to the whole window.
    readonly property real dialogWidth: Kirigami.Units.gridUnit * 26

    // Whether something new can be started. The backend does one thing at a time and
    // ignores what comes meanwhile: showing that as under way would wait for it forever.
    function idle() {
        if (backend.busy) {
            showPassiveNotification("Keepsake is still busy: " + backend.step + "…")
        }
        return !backend.busy
    }

    function openBackup(file) {
        if (!idle()) {
            return
        }
        opening = true
        wait()
        backend.openArchive(file)
    }

    function save(file, chosen, bundle) {
        if (!idle()) {
            return
        }
        saving = true
        wait()
        backend.save(file, chosen, bundle)
    }

    function compareWith(file) {
        if (!idle()) {
            return
        }
        opening = true
        wait()
        backend.compareWith(file)
    }

    function stopComparing() {
        if (!idle()) {
            return
        }
        opening = true
        wait()
        backend.stopComparing()
    }

    function closeBackup() {
        backend.closeArchive()
        plan = null
        choices = {}
        installs = {}
        restored = {}
        show(current)
    }

    function nothingToUndo(target) {
        return target.warnings.length ? target.warnings.join("\n")
            : "Nothing to undo: changes are gone or were never written."
    }

    // Ask before undoing the restore (or layout change, or undo) backed up in folder.
    function askUndo(folder) {
        const found = backend.undoView(folder)
        if (!found) {  // None arrives as undefined
            showPassiveNotification(folder + " is not a valid Keepsake backup folder.", "long")
        } else if (found.empty) {
            showPassiveNotification(nothingToUndo(found), "long")
        } else {
            undoTarget = found
            undoConfirm.open()
        }
    }

    function showResult(shown) {
        shownResult = shown
        pageStack.clear()
        pageStack.push(resultPage, shown)
    }

    function finishRestore() {
        if (!idle()) {
            return
        }
        backend.closeArchive()
        shownResult = null
        plan = null
        choices = {}
        installs = {}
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
            root.installs = {}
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
            root.showResult({ result: report, plan: root.plan, undo: false })
        }
        function onUndone(report) {
            root.restoring = root.undoing = false
            root.showResult({ result: report, plan: null, undo: true,
                broughtBack: !!root.undoTarget && root.undoTarget.brings_back })
        }
        function onFailed(message) {
            const wasBlocked = root.opening || root.saving || root.restoring
            root.opening = root.saving = root.restoring = root.undoing = false
            if (root.shownResult !== null) {
                root.showResult(root.shownResult)  // an undo from there that did not start
            } else if (wasBlocked && root.system !== null) {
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

    Component {
        id: restoresPage
        RestoresPage {}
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

    // Declared here, not pushed by its file name: a page the page stack loads itself sees
    // the stack's own "root", not this window's.
    Component {
        id: resultPage
        ResultPage {}
    }

    Component {
        id: restoringPage
        Kirigami.Page {
            objectName: "restoring"
            title: root.undoing ? "Undoing" : "Restoring"

            BusyView {
                determinate: true
                text: backend.step + "…"
                explanation: "Panels and the desktop disappear for a moment while they are "
                    + (root.undoing ? "put back." : "restored.")
            }
        }
    }

    SaveDialog {
        id: saveDialog
    }

    Kirigami.PromptDialog {
        id: confirm
        maximumWidth: root.dialogWidth
        title: "Restore now?"
        subtitle: (root.plan && root.plan.version === "newer"
                ? "This backup comes from a newer Plasma than this system; some settings may not come back as saved. "
                : "")
            + "Keepsake stops the Plasma shell while it writes, so panels and the desktop disappear for a moment. Every file it changes is backed up first."
        standardButtons: Kirigami.Dialog.Ok | Kirigami.Dialog.Cancel
        onAccepted: {
            if (!root.idle()) {
                return
            }
            root.restoring = true
            root.pageStack.clear()
            root.pageStack.push(restoringPage)
            backend.restore()
        }
    }

    Kirigami.PromptDialog {
        id: undoConfirm
        maximumWidth: root.dialogWidth
        title: !root.undoTarget ? ""
            : (root.undoTarget.brings_back ? "Bring back " : "Undo ") + root.undoTarget.about + "?"
        subtitle: {
            const target = root.undoTarget
            if (!target) {
                return ""
            }
            let changes = []
            if (target.put_back > 0) {
                changes.push("puts back the earlier version of " + root.count(target.put_back, "file"))
            }
            if (target.remove > 0) {
                changes.push("takes away " + root.count(target.remove, "file or folder", "files or folders")
                    + " it created")
            }
            if (target.favourites > 0) {
                changes.push("turns back " + root.count(target.favourites, "launcher favourite"))
            }
            const said = changes.join(", ")
            return "This " + said.replace(/, ([^,]*)$/, " and $1") + ". "
                + (target.left > 0 ? root.count(target.left, "file or folder", "files or folders")
                    + " added since to the restored folders " + (target.left === 1 ? "stays. " : "stay. ") : "")
                + (target.outside.length ? root.count(target.outside.length, "file")
                    + " outside your home folder cannot be put back, as the folder is gone. " : "")
                + (target.later.length ? "Some of these files were changed again by "
                    + target.later.join(" and ") + "; that goes as well. " : "")
                + target.warnings.map(w => "Warning: " + w + ". ").join("")
                + "Keepsake stops the Plasma shell while it writes, so panels and the desktop disappear for a moment. "
                + "What the undo changes is backed up first, so it can be undone as well."
        }
        standardButtons: Kirigami.Dialog.Ok | Kirigami.Dialog.Cancel
        onAccepted: {
            if (!root.idle()) {
                return
            }
            root.restoring = root.undoing = true
            root.pageStack.clear()
            root.pageStack.push(restoringPage)
            backend.undo(root.undoTarget.folder)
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
