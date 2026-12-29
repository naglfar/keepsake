import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import org.kde.kirigamiaddons.formcard as FormCard

// The settings of one category, key by key: as they are on this system, or, with a backup
// open, what a restore would change.
Kirigami.ScrollablePage {
    id: page

    required property string categoryId

    readonly property var category: root.categories.find(c => c.id === categoryId) || ({ title: categoryId, description: "" })
    readonly property var decisions: root.plan ? root.plan.decisions.filter(d => d.category === categoryId) : []
    // Folders with files, such as color schemes, and what is known of them.
    readonly property var dataRows: root.backupMode
        ? root.plan.data.filter(d => d.category === categoryId).map(d => ({
            about: d.about,
            where: d.where,
            path: d.path,
            left: !root.comparing && (d.system_specific > 0 || d.only_started && !!d.kept) && !root.takenSpecific[categoryId],
            kept: !root.comparing && root.asks(d) ? d.kept : "",
            files: root.asks(d) && !root.comparing ? ""
                : (d.system_specific > 0 || d.only_started && d.kept) && d.new + d.changed === 0
                ? (root.takenSpecific[categoryId] ? i18nc("a file is", "Will be restored") : i18nc("a file is", "System-specific, will not be restored"))
                : (d.kind || d.title) && d.new + d.changed + d.removed === 0 ? i18nc("a file is", "Unchanged")
                : root.comparing
                ? i18nc("%1 to %3 are numbers of files, %4 a file name",
                        "Only in this backup: %1, changed: %2, only in %4: %3",
                        d.new, d.changed, d.removed, root.plan.base.file)
                : i18nc("%1 and %2 are numbers of files", "New files: %1, changed: %2", d.new, d.changed)
                    + (d.system_specific > 0 && !root.takenSpecific[categoryId]
                        ? ", " + i18np("%1 system-specific left out", "%1 system-specific left out", d.system_specific) : "")
        }))
        : systemData.data.map(d => ({ about: d.about, where: d.where, kept: "", url: d.url,
            files: d.files > 0 ? root.files(d.files) + ", " + d.size : "" }))
    // Only this system's: with a backup open, the page shows the plan.
    readonly property var systemData: root.backupMode ? ({ rows: [], data: [] })
        : backend.systemEntries(categoryId)

    readonly property var layout: root.layoutOf(categoryId)

    // Whether there is anything that only "Show all settings" shows.
    readonly property bool anyQuiet: root.backupMode ? root.changesIn(categoryId).quiet > 0
        : systemData.rows.some(r => r.quiet)

    // The settings to show: those that the user decides on have sections of their own, which show
    // them whether they are turned on or not. Turning them on must not change any of these, as
    // that would make the rows anew.
    readonly property var shownRows: root.rowsFor(categoryId)
    readonly property var specificRows: grouped(shownRows.filter(r => r.system_specific))
    readonly property var folderRows: grouped(shownRows.filter(r => !r.system_specific && r.folder_to_make))
    // Those of the list.
    readonly property var rows: grouped(shownRows.filter(r => !root.isAsked(r)))

    // Adds a header row whenever the file or group changes. The rows of a group are drawn as a
    // card: ``first`` and ``last`` are where it starts and ends.
    function grouped(items) {
        let result = []
        let last = null
        items.forEach((item, i) => {
            const first = item.section !== last
            if (first) {
                result.push({ header: true, text: item.section, url: item.url || "",
                    place: item.place || "", folder: item.folder === true })
                last = item.section
            }
            const next = items[i + 1]
            result.push(Object.assign({}, item, { first: first, last: !next || next.section !== item.section }))
        })
        return result
    }

    function settingsIn(rows) {
        return rows.filter(r => !r.header).length
    }

    // What is known of a setting's default. Every row says something, so that nobody has to
    // guess what an empty one means; only favorites have no default.
    function originText(row) {
        const text = originNote(row)
        return text.charAt(0).toLocaleUpperCase() + text.slice(1)
    }

    function originNote(row) {
        switch (row.origin) {
        case "default":
            return row.note || i18nc("a value is", "at the default")
        case "derived":
            return row.note || i18nc("a value is", "derived")
        case "unknown":
            return i18n("no default known")
        default:
            return row.note || ""
        }
    }

    // Below the name: the config key, unless that is the name; of a favorite its desktop file.
    function keyText(row) {
        return row.file ?? (row.raw !== row.key ? row.raw : "")
    }

    // How much of a row the names get, the rest is for the values: half, unless one side wraps
    // in more rows than the other can spare the room for. Each row counts once, however long it
    // is. One for the whole page, so that all values are below each other, from the rows that
    // always show: neither the search nor "Show all settings" moves the columns.
    readonly property real nameShare: shareFor(Sizes.cardWidthIn(list.width, Sizes.settingsWidth)
        - (Sizes.cardPadding + 1) * 2 - Kirigami.Units.largeSpacing)
    // How much of the space for the values the old one gets at most, in a comparison.
    readonly property real oldShare: 0.42

    function shareFor(width) {
        if (width <= 0) {
            return 0.5
        }
        let less = 0  // how many more rows gain from a narrower name than lose
        let more = 0
        for (const row of textWidths) {
            const name = nameLines(row, width * 0.5)
            const value = valueLines(row, width * 0.5)
            less += nameLines(row, width * 0.4) > name ? -1 : value > 1 ? 1 : 0
            more += valueLines(row, width * 0.4) > value ? -1 : name > 1 ? 1 : 0
        }
        return less > 0 && less >= more ? 0.4 : more > 0 ? 0.6 : 0.5
    }

    // About how many lines a name or a value needs, also those that are cut off.
    function nameLines(row, width) {
        return Math.ceil(row.name / width)
    }

    function valueLines(row, width) {
        const forOld = Math.min(row.old, width * oldShare)
        return Math.max(Math.ceil(row.value / (width - forOld - row.between)),
            forOld > 0 ? Math.ceil(row.old / forOld) : 0, Math.ceil(row.note / width))
    }

    // How wide the texts of each row are in one line. ``name`` includes the config
    // key below it, ``between`` is what a comparison has between the old value and the new one.
    readonly property var textWidths: {
        // Read here to measure again with another font; advanceWidth() alone does not do that.
        const fonts = [normal.font, small.font]
        const all = (root.backupMode ? root.allRows(categoryId) : systemData.rows)
            .filter(r => !onlyName(r))
        const usual = all.filter(r => !r.quiet)
        const square = Kirigami.Units.iconSizes.small
        return (usual.length > 0 ? usual : all).map(row => ({
            name: Math.max(normal.advanceWidth(row.key), small.advanceWidth(keyText(row))),
            value: (row.diff || (row.value ?? null) !== null ? normal.advanceWidth(shown(row.value)) : 0)
                + (row.color ? square : 0),
            note: small.advanceWidth(originText(row)),
            old: row.diff ? normal.advanceWidth(shown(row.old)) + (row.old_color ? square : 0) : 0,
            between: row.diff ? square + Kirigami.Units.largeSpacing * 2 : 0
        }))
    }
    FontMetrics { id: normal; font: Kirigami.Theme.defaultFont }
    // By way of a label: given the font itself, FontMetrics takes another size.
    FontMetrics { id: small; font: smallLabel.font }
    SmallText { id: smallLabel }

    // Whether a row has nothing beside its name, as the favorites of this system. The name then
    // gets all of it, and the row has no say in how the others are divided.
    function onlyName(row) {
        return !row.diff && (row.value ?? null) === null && originText(row) === ""
    }

    // The row at the top once scrolled down, 0 before that.
    function firstRow() {
        return list.atTop ? 0 : Math.max(0, list.indexAt(list.width / 2, list.contentY))
    }

    function showRow(index) {
        list.atTop = false
        list.positionViewAtIndex(Math.min(index, list.count - 1), ListView.Beginning)
    }

    // Long names and values wrap; what needs more lines than this is cut off, with a tooltip.
    readonly property int maximumLines: 3

    function shown(value) {
        // Shortcuts keep several keys apart with tabs.
        if (value === null || value === undefined) {
            return i18n("(not set)")
        }
        return value === "" ? i18n("(empty)") : String(value).replace(/\t/g, " / ")
    }

    // The gray line below a name or a value.
    component SmallText: QQC2.Label {
        Layout.fillWidth: true
        visible: text !== ""
        elide: Text.ElideRight
        font: backend.smallFont || Kirigami.Theme.smallFont
        opacity: 0.6
        HoverHandler { id: smallHover }
        QQC2.ToolTip.visible: smallHover.hovered && truncated
        QQC2.ToolTip.text: text
        QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
    }

    title: category.title
    actions: root.pageActions

    // The gray behind the cards that FormCardPage has.
    background: Rectangle {
        Kirigami.Theme.colorSet: Kirigami.Theme.Window
        Kirigami.Theme.inherit: false
        color: Kirigami.ColorUtils.linearInterpolation(Kirigami.Theme.backgroundColor, view.Kirigami.Theme.backgroundColor, 0.5)

        Item {
            id: view
            Kirigami.Theme.colorSet: Kirigami.Theme.View
            Kirigami.Theme.inherit: false
        }
    }

    ListView {
        id: list
        model: page.rows
        reuseItems: true

        // A list keeps its rows in place when what is above them grows, which happens as the
        // page is laid out: the page would start scrolled down.
        property bool atTop: true
        // Whether it moves by itself, as what is above the rows has another height. Its start also
        // moves on a long way down, once it knows the height of more rows: that is the user's.
        property bool settling: false
        property real heightAbove: 0
        onContentYChanged: if (!settling) atTop = contentY <= originY + 1
        onOriginYChanged: {
            const changed = headerItem.height !== heightAbove
            heightAbove = headerItem.height
            if (atTop && changed) {
                settling = true
                Qt.callLater(stayAtTop)
            }
        }
        // Asked again, as the page may have been scrolled since, such as by showFiles().
        function stayAtTop() {
            if (atTop) {
                positionViewAtBeginning()
            }
            settling = false
        }

        // Other rows would start at the top, away from the switch that brought them.
        function keepPlace(change) {
            const place = contentY - originY
            change()
            forceLayout()
            contentY = originY + Math.max(0, Math.min(place, contentHeight - height))
        }

        // The heading of the files to the top, or as far as the page goes.
        function showFiles() {
            atTop = false  // as in showRow(), or it would go back there
            positionViewAtEnd()  // also lays out the rows before it, so that the place is known
            contentY = Math.min(contentY, footerItem.y)
        }

        header: ColumnLayout {
            width: list.width
            spacing: 0

            // What the page is about: more than an explanation of a card.
            CardText {
                limit: Sizes.settingsWidth
                Layout.topMargin: Sizes.pageTop + Sizes.cardPadding  // as above a heading
                // A heading below has enough space of its own, the card of a restore has none.
                Layout.bottomMargin: root.backupMode && !root.comparing ? Sizes.cardPadding : 0
                visible: text !== ""
                text: page.category.description
                color: Kirigami.Theme.textColor
                font.pointSize: Kirigami.Theme.defaultFont.pointSize * 1.1
            }

            Card {
                limit: Sizes.settingsWidth
                visible: root.backupMode && !root.comparing
                FormCard.FormSwitchDelegate {
                    text: i18n("Restore this category")
                    readonly property int total: root.changeCount(page.categoryId) + root.fileCount(page.categoryId)
                    description: total === 0 ? i18n("Nothing changes") : root.leftOutText(page.categoryId)
                    enabled: total > 0
                    checked: total > 0 && root.isRestored(page.categoryId)
                    onToggled: root.setRestored(page.categoryId, checked)

                    Tint {
                        type: root.isLeftOut(page.categoryId) ? Kirigami.MessageType.Warning : Kirigami.MessageType.Information
                    }
                }
            }

            // The list below has nothing but numbers and internal names, which does not look as if
            // the panels were saved. Until there is a page that shows the layout.
            Kirigami.InlineMessage {
                Layout.fillWidth: true
                Layout.maximumWidth: Sizes.cardWidthIn(list.width, Sizes.settingsWidth)
                Layout.alignment: Qt.AlignHCenter
                Layout.topMargin: Kirigami.Units.largeSpacing
                readonly property var parts: page.layout ? root.layoutParts(page.layout) : []
                readonly property string contents: parts.length === 2
                    ? i18nc("%1 is a number of panels, %2 of widgets", "%1 and %2", parts[0], parts[1]) : parts.join("")
                visible: contents !== ""
                type: Kirigami.MessageType.Information
                text: [
                    root.backupMode
                        ? i18nc("%1 is such as 2 panels and 13 widgets", "This backup contains the whole layout: %1 with their settings and positions.", contents)
                        : i18nc("%1 is such as 2 panels and 13 widgets", "A backup contains your whole layout: %1 with their settings and positions.", contents),
                    root.backupMode && !root.comparing ? i18n("Restoring them replaces the current ones.") : "",
                    i18n("For now, this page only shows the entries of the layout file.")
                ].filter(s => s).join(" ")
            }

            // The files are at the end of the page, where they are for this system as well.
            Kirigami.InlineMessage {
                readonly property int kept: root.keptFiles(page.categoryId).length
                Layout.fillWidth: true
                Layout.maximumWidth: Sizes.cardWidthIn(list.width, Sizes.settingsWidth)
                Layout.alignment: Qt.AlignHCenter
                Layout.topMargin: Kirigami.Units.largeSpacing
                visible: kept > 0 && root.isRestored(page.categoryId)
                type: Kirigami.MessageType.Warning
                text: i18np("%1 file is only restored if you turn it on.",
                            "%1 files are only restored if you turn them on.", kept)
                actions: Kirigami.Action {
                    text: i18nc("a button that scrolls to them", "Show files")
                    icon.name: "go-down"
                    onTriggered: list.showFiles()
                }
            }

            // Changed defaults, to decide before restoring.
            CardHeader {
                limit: Sizes.settingsWidth
                visible: page.decisions.length > 0
                topPadding: Sizes.sectionTop
                title: root.comparing ? i18n("Defaults that differ") : i18n("Defaults that differ on this system")
            }
            CardText {
                limit: Sizes.settingsWidth
                visible: page.decisions.length > 0
                text: root.comparing
                    ? i18n("These were left at their default in this backup, and the base backup's Plasma has another default for them.")
                    : i18n("You had not changed these settings, but their defaults are different here. Which ones should apply?")
            }
            Repeater {
                model: page.decisions
                delegate: Card {
                    id: decision
                    required property var modelData
                    required property int index
                    limit: Sizes.settingsWidth
                    Layout.topMargin: index > 0 ? Kirigami.Units.largeSpacing : 0

                    function shown(value, named) {
                        if (named) return named
                        return value === "true" ? i18nc("a setting is", "on") : value === "false" ? i18nc("a setting is", "off") : value
                    }

                    FormCard.FormTextDelegate {
                        text: decision.modelData.label || decision.modelData.key
                        // Where to find it in System Settings, or the key if it has no name;
                        // one that is explained needs neither.
                        description: decision.modelData.where
                            || (decision.modelData.label ? "" : decision.modelData.file + " [" + decision.modelData.group + "]")
                        hoverEnabled: true
                        QQC2.ToolTip.visible: hovered
                        QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                        QQC2.ToolTip.text: decision.modelData.file + " [" + decision.modelData.group + "] "
                            + decision.modelData.key + ": " + decision.modelData.old_default
                            + " → " + decision.modelData.new_default

                        // Until it is decided.
                        Tint {
                            wholeCard: true
                            type: root.openDecisions.some(d => d.index === decision.modelData.index)
                                ? Kirigami.MessageType.Error : Kirigami.MessageType.Information
                        }
                    }
                    FormCard.FormTextDelegate {
                        visible: root.comparing
                        text: i18nc("the default in this backup", "Here: %1", decision.shown(decision.modelData.old_default, decision.modelData.old_text))
                        description: i18nc("the backup compared with", "Default in the base: %1",
                            decision.shown(decision.modelData.new_default, decision.modelData.new_text))
                    }
                    // Set here since, and replaced by either choice.
                    FormCard.FormTextDelegate {
                        visible: !root.comparing && !!decision.modelData.set_here
                        text: i18n("Set here now: %1", decision.shown(decision.modelData.set_here || "", ""))
                    }
                    FormCard.FormRadioDelegate {
                        visible: !root.comparing
                        text: i18n("As in the backup: %1", decision.shown(decision.modelData.old_default, decision.modelData.old_text))
                        checked: root.choices[decision.modelData.index] === "keep"
                        onToggled: if (checked) root.choose(decision.modelData.index, "keep")
                    }
                    FormCard.FormRadioDelegate {
                        visible: !root.comparing
                        text: i18n("This system's default: %1", decision.shown(decision.modelData.new_default, decision.modelData.new_text))
                        checked: root.choices[decision.modelData.index] === "adopt"
                        onToggled: if (checked) root.choose(decision.modelData.index, "adopt")
                    }
                }
            }

            AskedSettings {
                // Files have no rows here; the search only finds rows.
                readonly property int files: root.specificFiles(page.categoryId)
                visible: rows.length > 0 || files > 0 && !root.searchText
                title: rows.length > 0 ? i18nc("%1 is how many there are", "System-specific settings (%1)", page.settingsIn(rows))
                    : i18nc("%1 is how many there are", "System-specific files (%1)", files)
                text: rows.length > 0 ? i18n("Also restore system-specific settings") : i18n("Also restore system-specific files")
                description: i18n("Meant for the system the backup is from, they may not fit here.")
                    + (files === 0 ? "" : " " + (rows.length === 0 ? i18n("They are listed under “Additional files”.")
                        : i18np("This also applies to %1 file under “Additional files”.",
                                "This also applies to %1 files under “Additional files”.", files)))
                rows: page.specificRows
                rowDelegate: anyRow
                canChange: root.isRestored(page.categoryId)
                checked: root.takenSpecific[page.categoryId] === true
                onToggled: on => root.setSystemSpecific(page.categoryId, on)
            }
            AskedSettings {
                visible: rows.length > 0
                title: i18nc("%1 is how many there are", "Missing folders (%1)", page.settingsIn(rows))
                text: i18n("Create missing folders")
                description: i18n("Without its folder, a setting stays as it is.")
                rows: page.folderRows
                rowDelegate: anyRow
                canChange: root.isRestored(page.categoryId)
                checked: root.foldersMade[page.categoryId] === true
                onToggled: on => root.setFoldersMade(page.categoryId, on)
            }

            CardHeader {
                limit: Sizes.settingsWidth
                visible: page.anyQuiet || (list.count > 0 && !page.category.favorites)
                topPadding: Sizes.sectionTop
                title: {
                    // Without a number if it is not what the sidebar counts.
                    const n = root.searchText ? page.settingsIn(page.rows)
                        : root.backupMode ? root.allRows(page.categoryId).filter(r => !r.quiet && !root.isAsked(r)).length
                        : root.shownCount(page.categoryId)
                    if (page.layout) {
                        return root.backupMode ? i18nc("%1 is how many there are", "Entries of the layout (%1)", n)
                            : i18n("Entries of the layout")
                    }
                    return i18nc("%1 is how many there are", "Settings (%1)", n)
                }
            }
            Card {
                limit: Sizes.settingsWidth
                visible: page.anyQuiet
                FormCard.FormSwitchDelegate {
                    text: i18n("Show all settings")
                    description: i18np("%1 additional setting at default value.",
                                       "%1 additional settings at default value.",
                                       root.quietCount(page.categoryId))
                    checked: root.showAll
                    onToggled: list.keepPlace(() => root.showAll = checked)
                }
            }

            Kirigami.PlaceholderMessage {
                Layout.fillWidth: true
                Layout.topMargin: Kirigami.Units.gridUnit * 3
                Layout.leftMargin: Kirigami.Units.gridUnit * 2
                Layout.rightMargin: Kirigami.Units.gridUnit * 2
                visible: page.shownRows.length === 0 && page.dataRows.length === 0 && page.decisions.length === 0
                icon.name: root.searchText && !root.backupMode ? "edit-find" : "checkmark"
                text: root.searchText ? i18n("No settings match “%1”", root.searchText)
                    : (root.comparing ? i18n("No differences here")
                        : root.backupMode ? i18n("Nothing changes here") : i18n("Nothing changed by you here"))
                explanation: page.anyQuiet && !root.showAll && !root.searchText ? i18n("Settings at their default are hidden.") : ""
            }
        }
        // Files that are copied as they are, such as color schemes. The settings above are in
        // files as well, but each is saved and restored by itself.
        footer: ColumnLayout {
            width: list.width
            spacing: 0

            CardHeader {
                limit: Sizes.settingsWidth
                visible: page.dataRows.length > 0
                topPadding: Sizes.sectionTop
                title: files > 0 ? i18nc("%1 is how many there are", "Additional files (%1)", files) : i18n("Additional files")
                readonly property int files: root.fileEntries(page.categoryId)
            }
            CardText {
                limit: Sizes.settingsWidth
                visible: page.dataRows.length > 0
                text: i18n("Not everything is a setting. These files are copied as a whole.")
            }
            Card {
                limit: Sizes.settingsWidth
                visible: page.dataRows.length > 0
                Repeater {
                    model: page.dataRows
                    delegate: ColumnLayout {
                        id: dataRow
                        required property var modelData
                        spacing: 0
                        FormCard.FormTextDelegate {
                            visible: dataRow.modelData.kept === "" && !dataRow.modelData.url
                            text: dataRow.modelData.about
                            description: [dataRow.modelData.where, dataRow.modelData.files].filter(s => s).join("\n")

                            Tint {
                                row: dataRow
                                type: dataRow.modelData.left === true && root.isRestored(page.categoryId)
                                    ? Kirigami.MessageType.Warning : Kirigami.MessageType.Information
                            }
                        }
                        ExternalRow {
                            visible: !!dataRow.modelData.url
                            text: dataRow.modelData.about
                            description: [dataRow.modelData.where, dataRow.modelData.files].filter(s => s).join("\n")
                            onClicked: Qt.openUrlExternally(dataRow.modelData.url)
                        }
                        FormCard.FormSwitchDelegate {
                            visible: dataRow.modelData.kept !== ""
                            text: dataRow.modelData.about
                            description: dataRow.modelData.where + "\n"
                                + (dataRow.modelData.kept === "differs"
                                    ? i18n("Another version is on this system. Turn on to replace it with the one from the backup.")
                                    : dataRow.modelData.kept === "hidden"
                                    ? i18n("In a hidden folder, where some programs run files by themselves. Turn on if you know this script.")
                                    : i18n("This system has a program of the same name. Turn on to restore this one anyway. It may then run in its place."))
                            checked: root.takenFiles[dataRow.modelData.path] === true
                            onToggled: root.setFileTaken(dataRow.modelData.path, checked)

                            Tint {
                                row: dataRow
                                type: !root.takenFiles[dataRow.modelData.path] && root.isRestored(page.categoryId)
                                    ? Kirigami.MessageType.Warning : Kirigami.MessageType.Information
                            }
                        }
                    }
                }
            }
            Item { Layout.preferredHeight: Kirigami.Units.gridUnit }
        }

        delegate: anyRow
    }

    // A row of ``grouped``, for the list and for the sections above it.
    Component {
        id: anyRow

        Loader {
            required property var modelData
            width: ListView.view ? ListView.view.width : parent ? parent.width : 0
            sourceComponent: modelData.header ? headerRow : keyRow

            // The file and group, lighter than the headings of the page.
            Component {
                id: headerRow
                FileHeader {
                    limit: Sizes.settingsWidth
                    text: modelData.text
                    url: modelData.url
                    place: modelData.place
                    folder: modelData.folder
                    opacity: 0.7
                }
            }

            Component {
                id: keyRow
                CardSlice {
                    id: slice
                    first: modelData.first === true
                    last: modelData.last === true
                    limit: Sizes.settingsWidth
                    // Not restored, as it is not turned on.
                    readonly property bool leftOut: root.isLeft(modelData, page.categoryId)
                    mark: leftOut && root.isRestored(page.categoryId) ? Kirigami.MessageType.Warning : Kirigami.MessageType.Information
                    implicitHeight: parts.implicitHeight + Kirigami.Units.largeSpacing * 2

                    RowLayout {
                        id: parts
                        opacity: slice.leftOut ? 0.7 : 1
                        anchors {
                            left: parent.left
                            right: parent.right
                            verticalCenter: parent.verticalCenter
                        }
                        spacing: Kirigami.Units.largeSpacing

                        ColumnLayout {
                            // The same for every row, so that the values are below each other.
                            Layout.minimumWidth: page.onlyName(modelData) ? parts.width
                                : Math.round(parts.width * page.nameShare)
                            Layout.maximumWidth: Layout.minimumWidth
                            Layout.alignment: Qt.AlignTop
                            spacing: 0

                            QQC2.Label {
                                Layout.fillWidth: true
                                text: modelData.key
                                wrapMode: Text.Wrap
                                maximumLineCount: page.maximumLines
                                elide: Text.ElideRight

                                // The name in full, and where System Settings shows it.
                                HoverHandler { id: keyHover }
                                QQC2.ToolTip.visible: keyHover.hovered && QQC2.ToolTip.text !== ""
                                QQC2.ToolTip.text: [truncated ? modelData.key : "", modelData.where || ""]
                                    .filter(s => s).join("\n")
                                QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                            }
                            SmallText {
                                text: page.keyText(modelData)
                            }
                        }
                        ColumnLayout {
                            visible: !page.onlyName(modelData)
                            Layout.alignment: Qt.AlignTop
                            spacing: 0

                            RowLayout {
                                spacing: Kirigami.Units.largeSpacing

                                // The squares are in the middle of the first line of their value.
                                FontMetrics { id: valueLine; font: valueLabel.font }

                                Swatch {
                                    value: modelData.old_color || ""
                                    Layout.alignment: Qt.AlignTop
                                    Layout.topMargin: Math.round((valueLine.height - height) / 2)
                                    Layout.rightMargin: Kirigami.Units.largeSpacing - parent.spacing  // closer to it
                                }
                                QQC2.Label {
                                    visible: modelData.diff === true
                                    Layout.maximumWidth: Math.round(parts.width * (1 - page.nameShare) * page.oldShare)
                                    Layout.alignment: Qt.AlignTop
                                    text: page.shown(modelData.old)
                                    wrapMode: Text.Wrap
                                    maximumLineCount: page.maximumLines
                                    elide: Text.ElideRight
                                    HoverHandler { id: oldHover }
                                    QQC2.ToolTip.visible: oldHover.hovered && truncated
                                    QQC2.ToolTip.text: text
                                    QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                                    font.strikeout: !slice.leftOut
                                    opacity: 0.6
                                }
                                Kirigami.Icon {
                                    visible: modelData.diff === true
                                    source: "arrow-right"
                                    Layout.preferredWidth: Kirigami.Units.iconSizes.small
                                    Layout.preferredHeight: Kirigami.Units.iconSizes.small
                                    Layout.alignment: Qt.AlignTop
                                }
                                Swatch {
                                    value: modelData.color || ""
                                    Layout.alignment: Qt.AlignTop
                                    Layout.topMargin: Math.round((valueLine.height - height) / 2)
                                    Layout.rightMargin: Kirigami.Units.largeSpacing - parent.spacing  // closer to it
                                }
                                QQC2.Label {
                                    id: valueLabel
                                    HoverHandler { id: valueHover }
                                    QQC2.ToolTip.visible: valueHover.hovered && truncated
                                    QQC2.ToolTip.text: text
                                    QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                                    Layout.fillWidth: true
                                    Layout.alignment: Qt.AlignTop
                                    // A favorite has no value, except what a restore does with it.
                                    text: modelData.diff || (modelData.value ?? null) !== null ? page.shown(modelData.value) : ""
                                    wrapMode: Text.Wrap
                                    maximumLineCount: page.maximumLines
                                    elide: Text.ElideRight
                                    opacity: modelData.origin === "default" || modelData.origin === "derived" ? 0.5 : 1
                                }
                            }
                            SmallText {
                                text: page.originText(modelData)
                            }
                        }
                    }
                }
            }
        }
    }
}
