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
                    ? d.path + ": " + d.new + " files only in this backup, " + d.changed + " changed, "
                        + d.removed + " only in " + root.plan.base.file
                    : d.path + ": " + d.new + " new, " + d.changed + " changed files")
        }
        return systemData.data.map(d => d.path + ": " + root.count(d.files, "file") + ", " + d.size)
    }
    // Only this system's: with a backup open, the page shows the plan.
    readonly property var systemData: root.backupMode ? ({ keys: [], data: [] })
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
            return row.note || "default"
        case "derived":
            return row.note || "derived"
        case "unknown":
            return "no default known"
        default:
            return row.note || ""
        }
    }

    function shown(value) {
        // Shortcuts keep several keys apart with tabs.
        if (value === null || value === undefined) {
            return "(not set)"
        }
        return value === "" ? "(empty)" : String(value).replace(/\t/g, " / ")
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
                visible: page.categoryId !== "favourites"
                FormCard.FormSwitchDelegate {
                    text: "Show all settings"
                    description: "Also those at their default, and colours that come with the colour scheme"
                    checked: root.showAll
                    onToggled: root.showAll = checked
                }
            }

            FormCard.FormCard {
                visible: root.backupMode && !root.comparing
                Layout.bottomMargin: Kirigami.Units.largeSpacing
                FormCard.FormSwitchDelegate {
                    text: "Restore this category"
                    readonly property int total: root.changeCount(page.categoryId) + root.fileCount(page.categoryId)
                    description: total === 0 ? "Nothing changes" : ""
                    enabled: total > 0
                    checked: total > 0 && root.isRestored(page.categoryId)
                    onToggled: root.setRestored(page.categoryId, checked)
                }
            }

            // Changed defaults, to decide before restoring.
            FormCard.FormHeader {
                visible: page.decisions.length > 0
                title: root.comparing ? "Defaults that differ" : "New defaults in this Plasma version"
            }
            QQC2.Label {
                visible: page.decisions.length > 0
                Layout.fillWidth: true
                Layout.leftMargin: Kirigami.Units.largeSpacing
                Layout.rightMargin: Kirigami.Units.largeSpacing
                Layout.bottomMargin: Kirigami.Units.largeSpacing
                wrapMode: Text.WordWrap
                opacity: 0.8
                text: root.comparing
                    ? "These were left at their default in this backup, and the base backup's Plasma "
                        + "has another default for them."
                    : "Plasma has changed these defaults since the backup was made. You had left "
                        + "them at the old default: keep them as they were, or take the new default."
            }
            Repeater {
                model: page.decisions
                delegate: FormCard.FormCard {
                    id: decision
                    required property var modelData
                    Layout.bottomMargin: Kirigami.Units.largeSpacing

                    function shown(value, named) {
                        if (named) return named
                        return value === "true" ? "on" : value === "false" ? "off" : value
                    }

                    FormCard.FormTextDelegate {
                        text: decision.modelData.label || decision.modelData.key
                        description: decision.modelData.where
                            || decision.modelData.file + " [" + decision.modelData.group + "]"
                        hoverEnabled: true
                        QQC2.ToolTip.visible: hovered
                        QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                        QQC2.ToolTip.text: decision.modelData.file + " [" + decision.modelData.group + "] "
                            + decision.modelData.key + ": " + decision.modelData.old_default
                            + " → " + decision.modelData.new_default
                    }
                    FormCard.FormTextDelegate {
                        visible: root.comparing
                        text: "Here: " + decision.shown(decision.modelData.old_default, decision.modelData.oldText)
                        description: "Default in the base: "
                            + decision.shown(decision.modelData.new_default, decision.modelData.newText)
                    }
                    FormCard.FormRadioDelegate {
                        visible: !root.comparing
                        text: "As before: " + decision.shown(decision.modelData.old_default, decision.modelData.oldText)
                        checked: root.choices[decision.modelData.index] === "keep"
                        onToggled: if (checked) root.choose(decision.modelData.index, "keep")
                    }
                    FormCard.FormRadioDelegate {
                        visible: !root.comparing
                        text: "New default: " + decision.shown(decision.modelData.new_default, decision.modelData.newText)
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
                    QQC2.ToolTip.visible: hovered && valueLabel.truncated
                    QQC2.ToolTip.text: page.shown(modelData.value)
                    QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay

                    contentItem: RowLayout {
                        spacing: Kirigami.Units.largeSpacing

                        QQC2.Label {
                            Layout.preferredWidth: Math.round(parent.width * 0.35)
                            text: modelData.key
                            elide: Text.ElideRight

                            // The config key and where System Settings shows it, for a
                            // named setting.
                            HoverHandler { id: keyHover }
                            QQC2.ToolTip.visible: keyHover.hovered && modelData.raw !== undefined && modelData.raw !== modelData.key
                            QQC2.ToolTip.text: (modelData.where ? modelData.where + "\n" : "") + modelData.raw
                            QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                        }
                        QQC2.Label {
                            visible: modelData.diff === true
                            Layout.maximumWidth: Math.round(parent.width * 0.25)
                            text: page.shown(modelData.old)
                            elide: Text.ElideRight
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
                            Layout.fillWidth: true
                            text: page.shown(modelData.value)
                            elide: Text.ElideRight
                            opacity: modelData.origin === "default" || modelData.origin === "derived" ? 0.5 : 1
                        }
                        QQC2.Label {
                            Layout.maximumWidth: Math.round(parent.width * 0.3)
                            text: page.originText(modelData)
                            elide: Text.ElideRight
                            font: Kirigami.Theme.smallFont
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
            text: root.searchText ? "No settings match “" + root.searchText + "”"
                : (root.comparing ? "No differences here"
                    : root.backupMode ? "Nothing changes here" : "Nothing changed by you here")
            explanation: !root.showAll && !root.searchText ? "Settings at their default are hidden; “Show all settings” shows them." : ""
        }
    }
}
