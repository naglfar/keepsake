import QtQuick
import org.kde.kirigami as Kirigami

// A small square in the color of a setting, a little lower than a line of text. The outline keeps
// one visible that is like the background; a transparent one lets a checkerboard through.
Item {
    id: swatch

    property string value: ""  // as #aarrggbb, "" for none

    visible: value !== ""
    implicitWidth: Kirigami.Units.iconSizes.small - 2
    implicitHeight: implicitWidth

    Grid {
        anchors.fill: parent
        visible: swatch.value !== "" && !swatch.value.startsWith("#ff")
        columns: 2
        Repeater {
            model: ["white", "silver", "silver", "white"]
            Rectangle {
                required property string modelData
                width: swatch.width / 2
                height: swatch.height / 2
                color: modelData
            }
        }
    }
    Rectangle {
        anchors.fill: parent
        color: swatch.value || "transparent"
        border.width: 1
        border.color: Kirigami.ColorUtils.linearInterpolation(
            Kirigami.Theme.backgroundColor, Kirigami.Theme.textColor, 0.4)
    }
}
