import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.kirigamiaddons.formcard as FormCard

// Settings that are only restored if the user turns them on: a switch for all of them, and what
// they are. They look the same way, on or off, so that nothing moves.
ColumnLayout {
    id: asked

    property alias title: heading.title
    property alias text: turnOn.text
    property alias description: turnOn.description
    property alias canChange: turnOn.enabled
    property alias checked: turnOn.checked
    property var rows: []
    property Component rowDelegate
    signal toggled(bool on)

    Layout.fillWidth: true
    spacing: 0

    CardHeader {
        id: heading
        limit: Sizes.settingsWidth
        topPadding: Sizes.sectionTop
    }
    Card {
        limit: Sizes.settingsWidth
        FormCard.FormSwitchDelegate {
            id: turnOn
            onToggled: asked.toggled(checked)

            Tint {
                type: turnOn.enabled && !turnOn.checked ? Kirigami.MessageType.Warning : Kirigami.MessageType.Information
            }
        }
    }
    Column {
        Layout.fillWidth: true
        Repeater {
            model: asked.rows
            delegate: asked.rowDelegate
        }
    }
}
