import QtQuick
import QtQuick.Dialogs
import QtQuick.Layouts
import QtQuick.Controls as QQC2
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
    // Reading this system stopped with an error, which a page shows.
    property bool readFailed: false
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
    // Paths of files that are only restored on request, and have been requested.
    property var takenFiles: ({})
    // Categories whose settings for another system are restored as well.
    property var takenSpecific: ({})
    property var foldersMade: ({})
    // Whether to restore what the user had added, by path, where that is not as at first.
    property var takenAdded: ({})
    property var restored: ({})

    readonly property bool backupMode: plan !== null
    readonly property string website: "https://github.com/naglfar/keepsake"

    // Closing mid-restore would end up with the Plasma shell stopped and files half written.
    onClosing: close => {
        if (restoring) {
            close.accepted = false
            showPassiveNotification(i18n("Restore is in progress: stopping now could leave your system in a broken state."), "long")
        } else if (saving) {
            close.accepted = false
            showPassiveNotification(i18n("The backup is still being written."), "long")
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
    // Store entries ticked to install from the backup.
    readonly property int chosenInstalls: plan ? plan.store.filter(e => e.status === "bundled" && installs[e.index]).length : 0
    // Differing defaults whose answer changes something here.
    readonly property bool defaultsChange: plan !== null && !comparing && plan.decisions.some(d => isRestored(d.category)
        && (choices[d.index] === "keep" ? d.current !== d.old_default
            : choices[d.index] === "adopt" && !!d.current && d.current !== d.new_default))
    // Only then the Plasma shell is stopped.
    readonly property bool settingsChange: defaultsChange
        || categories.some(c => isRestored(c.id) && changeCount(c.id) > 0)
    readonly property bool anythingToRestore: plan !== null && !plan.empty
        && (chosenInstalls > 0 || settingsChange || plan.added.some(a => addedChanges(a) && isAddedTaken(a)) || categories.some(c => isRestored(c.id) && fileCount(c.id) > 0))

    // Themes the restored settings name that are not here, without categories left out.
    readonly property var missingDesigns: plan
        ? plan.missing_designs.filter(d => isRestored(d.category)) : []

    // Notes and launchers of a panel layout that is not restored say nothing.
    readonly property bool layoutRestored: !plan
        || plan.config.filter(c => c.layout).every(c => isRestored(c.category))
    readonly property var notes: plan ? plan.notes.filter(n => n.category ? isRestored(n.category) : layoutRestored || n.about === "migrations" || n.about === "unreadable")
        .filter(n => n.about !== "folder" || leftFolders(n.category).length > 0)
        .filter((n, i, all) => all.findIndex(o => o.text === n.text) === i) : []  // two categories may use a wallpaper
    readonly property var missingApps: plan ? plan.missing_apps.filter(a => a.command ? isRestored(a.command) && (!a.system_specific || takenSpecific[a.command]) : layoutRestored || a.favorite) : []

    // Whether a restore changes the panels: the backup may have none, or the same ones.
    readonly property bool panelsReplaced: plan !== null
        && plan.config.some(c => c.layout && c.changes.length > 0 && isRestored(c.category))

    // The warning at a category that is off until the user switches it on; empty for most.
    function leftOutText(id) {
        switch (plan ? plan.left_out[id] : undefined) {
        case "newer-plasma":
            return i18n("From a newer major version of Plasma: you could end up without a panel.")
        case "no-settings-then":
            return i18n("Had no settings when the backup was made. Restoring it resets those made since.")
        default:
            return ""
        }
    }

    // -- what the pages share -----------------------------------------------------------

    function settings(n) {
        return i18np("%1 setting", "%1 settings", n)
    }

    function files(n) {
        return i18np("%1 file", "%1 files", n)
    }

    function favorites(n) {
        return i18np("%1 favorite", "%1 favorites", n)
    }

    readonly property var backupFilters: [
        i18nc("in a file dialog; %1 is a pattern", "Keepsake backups (%1)", "*.keepsake.tar.gz"),
        i18nc("in a file dialog; %1 is a pattern", "All files (%1)", "*")
    ]

    // What to expect of a restore or an undo.
    readonly property string shellStops: i18n("Panels and the desktop will disappear for a moment.")
    readonly property string backupFirst: i18n("An automatic backup will be created beforehand.")

    // The panels and widgets of this system or the backup; null for other categories.
    function layoutOf(id) {
        return id === "panels" ? (plan ? plan.layout : system ? system.layout : null) : null
    }

    function layoutParts(layout) {
        return [layout.panels > 0 ? i18np("%1 panel", "%1 panels", layout.panels) : "",
                layout.widgets > 0 ? i18np("%1 widget", "%1 widgets", layout.widgets) : ""].filter(s => s)
    }

    // What the number of a category in the sidebar is made of, in the same words everywhere.
    function summary(id) {
        if (!plan && !system) {
            return ""  // still being read
        }
        const category = categories.find(c => c.id === id)
        const kept = keptFiles(id).length
        const left = leftSpecific(id)
        const added = fileEntries(id) - kept
        const folders = leftFolders(id).length
        const layout = plan ? null : layoutOf(id)
        const n = shownCount(id) || (plan ? changeCount(id) : 0)
        const open = decisionsIn(id)
        const parts = [
            ...(layout ? layoutParts(layout) : n === 0 ? [] : [!plan && category.favorites ? favorites(n) : settings(n)]),
            added > 0 ? i18np("%1 additional file or folder", "%1 additional files or folders", added) : "",
            open > 0 ? i18ncp("settings", "%1 to decide", "%1 to decide", open) : "",
            kept > 0 ? i18np("%1 file left out", "%1 files left out", kept) : "",
            left > 0 ? i18np("%1 system-specific left out", "%1 system-specific left out", left) : "",
            folders > 0 ? i18np("%1 folder missing", "%1 folders missing", folders) : ""
        ].filter(s => s)
        return parts.length > 0 ? parts.join(", ")
            : plan ? i18n("Nothing changes")
            : category.keys > 0 ? i18n("Nothing changed by you here") : i18n("No settings yet")
    }

    // -- files the user has added ---------------------------------------------------------

    // Whether a restore would change something of it, or it differs between two backups.
    function addedChanges(added) {
        return added["new"] + added.changed + added.removed > 0
    }

    function isAddedTaken(added) {
        const chosen = takenAdded[added.shown]
        return chosen === undefined ? added.take : chosen
    }

    function setAddedTaken(path, on) {
        backend.setAddedTaken(path, on)
        const next = Object.assign({}, takenAdded)
        next[path] = on
        takenAdded = next
    }

    // How many there are, and how many of them are saved or restored.
    readonly property var added: {
        const all = plan ? plan.added.filter(a => addedChanges(a)) : system ? system.added : []
        const taken = all.filter(a => plan ? comparing || isAddedTaken(a) : !a.problem)
        return { total: all.length, taken: taken.length }
    }

    readonly property string addedSummary: {
        const left = added.total - added.taken
        if (added.total === 0) {
            return plan ? i18n("Nothing changes") : i18n("Settings of other programs, if you add them")
        }
        return [i18np("%1 file or folder", "%1 files or folders", added.total),
                left === 0 ? "" : plan ? i18ncp("files or folders", "%1 left out", "%1 left out", left)
                    : i18ncp("files or folders", "%1 cannot be saved", "%1 cannot be saved", left)].filter(s => s).join(", ")
    }

    function forgetChoices() {
        choices = {}
        installs = {}
        takenFiles = {}
        takenSpecific = {}
        foldersMade = {}
        takenAdded = {}
        restored = {}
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
        const said = choice === "keep"
            ? i18np("%1 setting stays as in the backup.", "%1 settings stay as in the backup.", open.length)
            : i18np("%1 setting gets this system's default.", "%1 settings get this system's default.", open.length)
        showPassiveNotification(said + " " + i18n("You can still change each in its category."))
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
        const found = (plan && plan.by_category[id]) || noChanges
        if (!found.system_specific && !(found.folders && found.folders.length > 0)) {
            return found
        }
        const rows = found.rows.filter(r => (takenSpecific[id] || !r.system_specific)
            && (foldersMade[id] || !r.folder_to_make))
        return { rows: rows, changes: rows.length, files: found.files + (takenSpecific[id] ? found.system_specific_files : 0),
            quiet: rows.filter(r => r.quiet).length }
    }

    // Settings that only fit the system the backup is from, if that is another one: how many
    // there are, and whether the user wants them.
    function systemSpecific(id) {
        const found = plan && plan.by_category[id]
        return found ? found.system_specific + startedScripts(id) : 0
    }

    // How many files are among them; they are not in the rows.
    function specificFiles(id) {
        const found = plan && plan.by_category[id]
        return found ? found.system_specific_files + startedScripts(id) : 0
    }

    // Scripts that are different here, and that only something uses that is left out itself, such
    // as the autostart: to decide on once that is turned on.
    function startedScripts(id) {
        return comparing ? 0 : plan.data.filter(d => d.category === id && d.only_started && d.kept && !d.system_specific).length
    }

    // How many of them are not restored, as the user has not turned them on.
    function leftSpecific(id) {
        return takenSpecific[id] ? 0 : systemSpecific(id)
    }

    function setSystemSpecific(id, on) {
        backend.setSystemSpecific(id, on)
        const next = Object.assign({}, takenSpecific)
        next[id] = on
        takenSpecific = next
    }

    // Settings that name a folder that is missing here and can be made.
    function missingFolders(id) {
        const found = plan && !comparing && plan.by_category[id]
        return found ? found.folders : []
    }

    function leftFolders(id) {
        return foldersMade[id] ? [] : missingFolders(id)
    }

    // All settings that are only restored if the user turns something on.
    function leftSettings(id) {
        return leftSpecific(id) + leftFolders(id).length
    }

    // Whether a setting is one of those, turned on or not.
    function isAsked(row) {
        return row.system_specific === true || !!row.folder_to_make
    }

    // Whether that is still off, so that the setting stays as it is.
    function isLeft(row, id) {
        return row.system_specific ? takenSpecific[id] !== true : row.folder_to_make ? foldersMade[id] !== true : false
    }

    function setFoldersMade(id, on) {
        backend.setFoldersMade(id, on)
        const next = Object.assign({}, foldersMade)
        next[id] = on
        foldersMade = next
    }

    function changeCount(id) {
        return changesIn(id).changes
    }

    // Whether the user has to decide on a file: not on a script while all that
    // uses it is left out.
    function asks(file) {
        return !!file.kept && (!file.only_started || takenSpecific[file.category] === true)
    }

    function fileCount(id) {
        const replaced = plan ? plan.data.filter(d => asks(d) && d.category === id && takenFiles[d.path]) : []
        return changesIn(id).files + replaced.length
    }

    // Files that are not restored unless the user wants it: there is another version here, or a
    // program of the same name, or it is a script in a hidden folder.
    function keptFiles(id) {
        return plan && !comparing ? plan.data.filter(d => asks(d) && d.category === id && !takenFiles[d.path]) : []
    }

    // A folder counts once, not each of its files, as a theme may have thousands. What is
    // system-specific in it counts as it does while it is left out.
    function fileEntries(id) {
        return plan ? plan.data.filter(d => d.category === id).reduce((n, d) => n
                + (asks(d) || d.new + d.changed + d.removed > 0 ? 1 : 0)
                + (takenSpecific[id] ? d.system_specific : 0), 0)
            : categories.find(c => c.id === id).files || 0
    }

    // What the page of a category lists. This system's layout counts by its panels and widgets,
    // as its entries are mostly numbers that Plasma writes for itself.
    function entryCount(id) {
        const layout = plan ? null : layoutOf(id)
        return (layout ? layout.panels + layout.widgets : shownCount(id)) + fileEntries(id) + leftSettings(id)
    }

    function setFileTaken(path, on) {
        backend.setFileTaken(path, on)
        const next = Object.assign({}, takenFiles)
        next[path] = on
        takenFiles = next
    }

    // How many settings of a category count, and how many only "Show all settings" lists. The
    // switch changes no number: it is about what is shown, not about what is saved or restored.
    function shownCount(id) {
        const found = changesIn(id)
        return plan ? found.rows.length - found.quiet : categories.find(c => c.id === id).listed || 0
    }

    function quietCount(id) {
        return plan ? changesIn(id).quiet : categories.find(c => c.id === id).quiet || 0
    }

    // All rows of a category, as on this system or as a restore would change them, also those
    // that are only restored if the user turns something on.
    function allRows(id) {
        return plan ? (plan.by_category[id] || noChanges).rows : system ? backend.systemEntries(id).rows : []
    }

    // Those that "Show all settings" and the search leave.
    function rowsFor(id) {
        const needle = searchText.toLowerCase()
        return allRows(id).filter(r => (showAll || !r.quiet) && (!needle || r.search.indexOf(needle) >= 0))
    }

    function decisionsIn(id) {
        // None when comparing, or if the category is not restored.
        return openDecisions.filter(d => d.category === id).length
    }

    // Left out by Keepsake; what users leave out themselves needs no warning.
    function isLeftOut(id) {
        return leftOutText(id) !== "" && !isRestored(id) && entryCount(id) > 0
    }

    // How a category is marked while a backup is open, as a MessageType: Error if there is
    // something to decide, Warning if something is not restored unless asked for.
    function markOf(id) {
        return decisionsIn(id) > 0 ? Kirigami.MessageType.Error
            : isLeftOut(id) || isRestored(id) && keptFiles(id).length + leftSettings(id) > 0 ? Kirigami.MessageType.Warning
            : Kirigami.MessageType.Information
    }

    // The color of such a mark, from the colors in use where it is shown.
    function toneOf(type, theme) {
        switch (type) {
        case Kirigami.MessageType.Error:
            return theme.negativeTextColor
        case Kirigami.MessageType.Warning:
            return theme.neutralTextColor
        default:
            return theme.highlightColor
        }
    }

    function show(id) {
        current = id
        let page = categoryPage
        if (id === "general") {
            page = generalPage
        } else if (id === "store") {
            page = storePage
        } else if (id === "added") {
            page = addedPage
        } else if (id === "restores") {
            page = restoresPage
        } else if (id === "about") {
            page = aboutPage
        }
        pageStack.clear()
        pageStack.push(page, page === categoryPage ? { categoryId: id } : {})
    }

    function wait() {
        readFailed = false
        pageStack.clear()
        pageStack.push(busyPage)
    }

    // Whether something new can be started. The backend does one thing at a time and
    // ignores what comes meanwhile: showing that as under way would wait for it forever.
    function idle() {
        if (backend.busy) {
            showPassiveNotification(i18nc("%1 is what it does, such as Saving", "Keepsake is still busy: %1…", backend.step))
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

    function save(file, chosen, bundle, leaveOut) {
        if (!idle()) {
            return
        }
        saving = true
        wait()
        backend.save(file, chosen, bundle, leaveOut)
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
        forgetChoices()
        show(current)
    }

    function nothingToUndo(target) {
        return target.warnings.length ? target.warnings.join("\n")
            : i18n("There is nothing left to undo here.")
    }

    // Ask before undoing the restore (or layout change, or undo) backed up in folder.
    function askUndo(folder) {
        const found = backend.undoView(folder)
        if (!found) {  // None arrives as undefined
            showPassiveNotification(i18n("%1 is not a Keepsake backup folder.", folder), "long")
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
        forgetChoices()
        current = "general"
        readSystem()
    }

    function readSystem() {
        system = null
        wait()
        backend.loadSystem()
    }

    // The first row a category's page showed before a refresh, to show it from there again.
    property int firstRow: 0

    // Settings may have been changed elsewhere since they were read.
    function refresh() {
        if (idle()) {
            const page = pageStack.currentItem
            firstRow = page.firstRow ? page.firstRow() : 0
            readSystem()
        }
    }

    readonly property list<Kirigami.Action> pageActions: [
        Kirigami.Action {
            text: i18n("Save backup…")
            icon.name: "document-save"
            visible: !root.backupMode
            enabled: !root.blocked
            onTriggered: saveDialog.open()
        },
        Kirigami.Action {
            text: i18n("Open backup…")
            icon.name: "document-open"
            visible: !root.backupMode
            enabled: !root.blocked
            onTriggered: openDialog.open()
        },
        Kirigami.Action {
            text: i18n("Compare with…")
            icon.name: "document-compare"
            visible: root.backupMode && !root.comparing
            enabled: !root.blocked
            tooltip: i18n("Show what differs from another backup instead of this system")
            onTriggered: compareDialog.open()
        },
        Kirigami.Action {
            text: i18n("Stop comparing")
            icon.name: "go-previous"
            visible: root.comparing
            enabled: !root.blocked
            onTriggered: root.stopComparing()
        },
        Kirigami.Action {
            text: i18nc("a button", "Restore…")
            icon.name: "document-revert"
            visible: root.backupMode && !root.comparing
            enabled: root.anythingToRestore && root.undecided === 0 && !root.blocked
            tooltip: root.undecided > 0 ? i18n("Decide on the differing defaults first") : ""
            onTriggered: confirm.open()
        },
        Kirigami.Action {
            text: i18n("Close backup")
            icon.name: "window-close"
            visible: root.backupMode
            enabled: !root.blocked
            onTriggered: root.closeBackup()
        }
    ]

    // -- window -------------------------------------------------------------------------

    globalDrawer: Sidebar {}

    // Alt+Left: from every page back to the overview, which is where all of them start.
    Shortcut {
        sequences: [StandardKey.Back]
        enabled: root.current !== "general" && !root.blocked
        onActivated: root.show("general")
    }

    Shortcut {
        sequences: [StandardKey.Refresh]
        enabled: !root.backupMode && !root.blocked
        onActivated: root.refresh()
    }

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
            if (root.firstRow > 0) {
                root.pageStack.currentItem.showRow(root.firstRow)
                root.firstRow = 0
            }
        }
        function onPlanReady(view) {
            root.opening = false
            root.plan = view
            root.forgetChoices()
            const off = {}
            for (const id of Object.keys(view.left_out)) {
                off[id] = false
            }
            root.restored = off
            root.show("general")
        }
        function onSaved(path, size) {
            root.saving = false
            root.show(root.current)
            root.showPassiveNotification(i18nc("a file and its size", "Saved %1 (%2)", path, size), "long")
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
        function onAddedChanged(rows, message) {
            root.system = Object.assign({}, root.system, { added: rows })
            root.showPassiveNotification(message, "long")
        }
        function onAddingAsks(rows) {
            addConfirm.files = rows
            addConfirm.open()
        }
        function onFailed(message) {
            if (root.stopWaiting(message)) {
                root.showPassiveNotification(message, "long")
            }
        }
        function onFaulted(details) {
            root.stopWaiting("")
            faultDialog.show(details)
        }
    }

    // Back from the page that shows what is under way, to where it was started. Without this
    // system's settings there is nowhere to go: a page says why, and this returns false.
    function stopWaiting(reason) {
        const wasBlocked = root.opening || root.saving || root.restoring
        root.opening = root.saving = root.restoring = root.undoing = false
        if (root.shownResult !== null) {
            root.showResult(root.shownResult)  // an undo from there that did not start
        } else if (root.system === null) {
            readFailed = true
            pageStack.clear()
            pageStack.push(unreadPage, { reason: reason })
            return false
        } else if (wasBlocked) {
            root.show(root.current)
        }
        return true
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
        id: addedPage
        AddedPage {}
    }

    Component {
        id: restoresPage
        RestoresPage {}
    }

    Component {
        id: aboutPage
        AboutPage {}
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
            title: root.opening ? (backend.step || i18n("Opening the backup")) : (root.saving ? i18n("Saving a backup") : "Keepsake")

            BusyView {
                text: i18nc("%1 is what is being done", "%1…", backend.busy ? backend.step : i18n("Reading your settings"))
            }
        }
    }

    // This system could not be read. Nothing else works without it, so it can be tried again.
    Component {
        id: unreadPage
        Kirigami.Page {
            id: unread
            property string reason
            title: "Keepsake"

            Kirigami.PlaceholderMessage {
                anchors.centerIn: parent
                width: Math.min(parent.width, Sizes.cardWidth) - Kirigami.Units.gridUnit * 2
                icon.name: "data-error"
                text: i18n("Your settings could not be read")
                explanation: unread.reason
                helpfulAction: Kirigami.Action {
                    icon.name: "view-refresh"
                    text: i18n("Try again")
                    onTriggered: {
                        if (root.idle()) {
                            root.readSystem()
                        }
                    }
                }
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
            title: root.undoing ? i18nc("under way", "Undoing") : i18nc("under way", "Restoring")

            BusyView {
                determinate: true
                text: i18nc("%1 is what is being done", "%1…", backend.step)
                explanation: root.undoing || root.settingsChange
                    ? i18n("Panels and the desktop disappear for a moment while they are restored.") : ""
            }
        }
    }

    SaveDialog {
        id: saveDialog
    }

    FaultDialog {
        id: faultDialog
    }

    Question {
        id: addConfirm
        property var files: []
        title: i18n("Add to your backups?")
        acceptText: i18nc("a button", "Add")
        paragraphs: files.map(f => f.path + "\n" + [
            f.warning ? f.warning + "." : "",
            f.large ? i18nc("%1 is a size, such as 2 GiB", "Large (%1), and saved anew with each backup.", f.size) : ""
        ].filter(s => s).join("\n"))
        onAccepted: {
            if (root.idle()) {
                backend.confirmAdding()
            }
        }
    }

    Question {
        id: confirm
        title: i18n("Restore settings?")
        acceptText: i18nc("a button", "Restore")
        paragraphs: [
            root.plan && root.plan.version === "newer"
                ? i18n("This backup is from a newer Plasma. Some settings may not come back as saved.") : "",
            root.panelsReplaced ? i18n("Your current panels will be replaced.") : "",
            root.chosenInstalls > 0
                ? i18np("%1 entry from the KDE Store will be installed from the backup.",
                        "%1 entries from the KDE Store will be installed from the backup.", root.chosenInstalls) : "",
            root.settingsChange ? root.shellStops : "",
            root.backupFirst
        ].filter(s => s)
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

    Question {
        id: undoConfirm
        title: root.undoTarget ? root.undoTarget.question : ""
        acceptText: root.undoTarget && root.undoTarget.brings_back ? i18n("Bring it back") : i18nc("a button", "Undo")
        paragraphs: {
            const target = root.undoTarget
            if (!target) {
                return []
            }
            const does = [
                [target.put_back,
                 i18np("Restore the earlier version of %1 file", "Restore the earlier versions of %1 files", target.put_back),
                 i18np("This will restore the earlier version of %1 file.",
                       "This will restore the earlier versions of %1 files.", target.put_back)],
                [target.remove,
                 i18np("Remove %1 newly created file or folder", "Remove %1 newly created files or folders", target.remove),
                 i18np("This will remove %1 newly created file or folder.",
                       "This will remove %1 newly created files or folders.", target.remove)],
                [target.favorites,
                 i18np("Change %1 launcher favorite", "Change %1 launcher favorites", target.favorites),
                 i18np("This will change %1 launcher favorite.", "This will change %1 launcher favorites.", target.favorites)]
            ].filter(([count]) => count > 0)
            // A list, but for a single point: that is a sentence.
            let said = [does.length === 1 ? does[0][2] : does.map(([count, point]) => "• " + point).join("\n")]
            // What is out of the ordinary matters most for the decision, so it comes next.
            if (target.left > 0) {
                said.push(i18np("%1 file or folder added since then will be kept.",
                                "%1 files or folders added since then will be kept.", target.left))
            }
            if (target.outside.length) {
                said.push(i18np("%1 file cannot be restored because its folder is missing.",
                                "%1 files cannot be restored because their folders are missing.",
                                target.outside.length))
            }
            if (target.later.length) {
                said.push(i18nc("%1 lists later changes, such as Restore of 2026-12-23 16:45",
                                "Some of these files were changed again later (%1). Those changes will be undone too.",
                                target.later.join(", ")))
            }
            for (const warning of target.warnings) {
                said.push(i18n("Warning: %1.", warning))
            }
            said.push(root.shellStops, root.backupFirst)
            return said.filter(s => s)
        }
        FileList {
            id: undoFiles
            Layout.fillWidth: true
            Layout.topMargin: Kirigami.Units.largeSpacing
            rows: root.undoTarget ? root.undoTarget.files : []
        }
        onAboutToShow: undoFiles.expanded = false
        footerLeadingComponent: QQC2.Button {
            visible: undoFiles.rows.length > 0
            icon.name: "view-list-details"
            text: undoFiles.expanded ? i18n("Hide files") : i18n("Show files")
            onClicked: undoFiles.expanded = !undoFiles.expanded
        }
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
        title: i18n("Open backup")
        fileMode: FileDialog.OpenFile
        currentFolder: backend.lastSave ? "file://" + backend.lastSave.folder : ""
        nameFilters: root.backupFilters
        onAccepted: root.openBackup(selectedFile.toString())
    }

    FileDialog {
        id: compareDialog
        title: i18n("Compare with backup")
        fileMode: FileDialog.OpenFile
        currentFolder: openDialog.currentFolder
        nameFilters: openDialog.nameFilters
        onAccepted: root.compareWith(selectedFile.toString())
    }
}
