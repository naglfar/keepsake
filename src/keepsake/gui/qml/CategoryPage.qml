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
    readonly property var dataRows: {
        if (root.backupMode) {
            return root.plan.data.filter(d => d.category === categoryId)
                .map(d => root.comparing
                    ? i18nc("%1 is a folder, %2 to %4 numbers of files, %5 a file name",
                            "%1: files only in this backup: %2, changed: %3, only in %5: %4",
                            d.path, d.new, d.changed, d.removed, root.plan.base.file)
                    : i18nc("%1 is a folder, %2 and %3 numbers of files", "%1: new files: %2, changed: %3",
                            d.path, d.new, d.changed))
        }
        return systemData.data.map(d => d.path + ": " + root.files(d.files) + ", " + d.size)
    }
    // Only this system's: with a backup open, the page shows the plan.
    readonly property var systemData: root.backupMode ? ({ rows: [], data: [] })
        : backend.systemEntries(categoryId)

    // Rows of the list, with a header row whenever the file or group changes.
    readonly property var rows: {
        const items = root.rowsFor(categoryId)
        let result = []
        let last = null
        for (const item of items) {
            if (item.section !== last) {
                result.push({ header: true, text: item.section })
                last = item.section
            }
            result.push(item)
        }
        return result
    }

    function originText(row) {
        switch (row.origin) {
        case "default":
            return row.note || i18nc("a value is", "default")
        case "derived":
            return row.note || i18nc("a value is", "derived")
        case "unknown":
            return i18n("no default known")
        default:
            return row.note || ""
        }
    }

    function shown(value) {
        // Shortcuts keep several keys apart with tabs.
        if (value === null || value === undefined) {
            return i18n("(not set)")
        }
        return value === "" ? i18n("(empty)") : String(value).replace(/\t/g, " / ")
    }

    title: category.title
    actions: root.pageActions

    ListView {
        id: list
        model: page.rows
        reuseItems: true

        header: ColumnLayout {
            width: list.width
            spacing: 0

            QQC2.Label {
                Layout.fillWidth: true
                Layout.margins: Kirigami.Units.largeSpacing
                visible: text !== ""
                text: page.category.description
                wrapMode: Text.Wrap
                opacity: 0.8
            }

            FormCard.FormCard {
                Layout.bottomMargin: Kirigami.Units.largeSpacing
                visible: !page.category.favorites
                FormCard.FormSwitchDelegate {
                    text: i18n("Show all settings")
                    description: i18n("Also those at their default, and colors that come with the color scheme")
                    checked: root.showAll
                    onToggled: root.showAll = checked
                }
            }

            FormCard.FormCard {
                visible: root.backupMode && !root.comparing
                Layout.bottomMargin: Kirigami.Units.largeSpacing
                FormCard.FormSwitchDelegate {
                    text: i18n("Restore this category")
                    readonly property int total: root.changeCount(page.categoryId) + root.fileCount(page.categoryId)
                    description: total === 0 ? i18n("Nothing changes") : root.leftOutText(page.categoryId)
                    enabled: total > 0
                    checked: total > 0 && root.isRestored(page.categoryId)
                    onToggled: root.setRestored(page.categoryId, checked)
                }
            }

            // Changed defaults, to decide before restoring.
            FormCard.FormHeader {
                visible: page.decisions.length > 0
                title: root.comparing ? i18n("Defaults that differ") : i18n("Defaults that differ on this system")
            }
            FormCard.FormSectionText {
                visible: page.decisions.length > 0
                text: root.comparing
                    ? i18n("These were left at their default in this backup, and the base backup's Plasma has another default for them.")
                    : i18n("These settings have another default on this system. You had not changed them when the backup was made: keep them as they were then, or take this system's default.")
            }
            Repeater {
                model: page.decisions
                delegate: FormCard.FormCard {
                    id: decision
                    required property var modelData
                    Layout.bottomMargin: Kirigami.Units.largeSpacing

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
                    }
                    FormCard.FormTextDelegate {
                        visible: root.comparing
                        text: i18nc("the default in this backup", "Here: %1", decision.shown(decision.modelData.old_default, decision.modelData.old_text))
                        description: i18nc("the backup compared with", "Default in the base: %1",
                            decision.shown(decision.modelData.new_default, decision.modelData.new_text))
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

            Repeater {
                model: page.dataRows
                delegate: QQC2.Label {
                    required property string modelData
                    Layout.fillWidth: true
                    Layout.leftMargin: Kirigami.Units.largeSpacing
                    text: modelData
                    opacity: 0.8
                }
            }
        }

        delegate: Loader {
            required property var modelData
            width: ListView.view.width
            sourceComponent: modelData.header ? headerRow : keyRow

            Component {
                id: headerRow
                Kirigami.ListSectionHeader {
                    text: modelData.text
                }
            }

            Component {
                id: keyRow
                QQC2.ItemDelegate {
                    hoverEnabled: true
                    // The other parts of the row have their own.
                    QQC2.ToolTip.visible: valueHover.hovered && valueLabel.truncated
                    QQC2.ToolTip.text: page.shown(modelData.value)
                    QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay

                    contentItem: RowLayout {
                        spacing: Kirigami.Units.largeSpacing

                        QQC2.Label {
                            Layout.preferredWidth: Math.round(parent.width * 0.35)
                            text: modelData.key
                            elide: Text.ElideRight

                            // The name in full, and for a named setting where System
                            // Settings shows it and the config key.
                            readonly property bool named: modelData.raw !== undefined && modelData.raw !== modelData.key
                            HoverHandler { id: keyHover }
                            QQC2.ToolTip.visible: keyHover.hovered && (named || truncated)
                            QQC2.ToolTip.text: [truncated ? modelData.key : "", named ? modelData.where : "", named ? modelData.raw : ""]
                                .filter(s => s).join("\n")
                            QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                        }
                        QQC2.Label {
                            visible: modelData.diff === true
                            Layout.maximumWidth: Math.round(parent.width * 0.25)
                            text: page.shown(modelData.old)
                            elide: Text.ElideRight
                            HoverHandler { id: oldHover }
                            QQC2.ToolTip.visible: oldHover.hovered && truncated
                            QQC2.ToolTip.text: text
                            QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                            font.strikeout: true
                            opacity: 0.6
                        }
                        Kirigami.Icon {
                            visible: modelData.diff === true
                            source: "arrow-right"
                            Layout.preferredWidth: Kirigami.Units.iconSizes.small
                            Layout.preferredHeight: Kirigami.Units.iconSizes.small
                        }
                        QQC2.Label {
                            id: valueLabel
                            HoverHandler { id: valueHover }
                            Layout.fillWidth: true
                            text: page.shown(modelData.value)
                            elide: Text.ElideRight
                            opacity: modelData.origin === "default" || modelData.origin === "derived" ? 0.5 : 1
                        }
                        QQC2.Label {
                            Layout.maximumWidth: Math.round(parent.width * 0.3)
                            text: page.originText(modelData)
                            elide: Text.ElideRight
                            HoverHandler { id: originHover }
                            QQC2.ToolTip.visible: originHover.hovered && truncated
                            QQC2.ToolTip.text: text
                            QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                            font: backend.smallFont || Kirigami.Theme.smallFont
                            opacity: 0.6
                        }
                    }
                }
            }
        }

        Kirigami.PlaceholderMessage {
            anchors.centerIn: parent
            width: parent.width - Kirigami.Units.gridUnit * 4
            visible: list.count === 0 && page.dataRows.length === 0 && page.decisions.length === 0
            icon.name: root.searchText && !root.backupMode ? "edit-find" : "checkmark"
            text: root.searchText ? i18n("No settings match “%1”", root.searchText)
                : (root.comparing ? i18n("No differences here")
                    : root.backupMode ? i18n("Nothing changes here") : i18n("Nothing changed by you here"))
            explanation: !root.showAll && !root.searchText ? i18n("Settings at their default are hidden; “Show all settings” shows them.") : ""
        }
    }
}
