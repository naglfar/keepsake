import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import org.kde.kirigamiaddons.formcard as FormCard

// What Keepsake is, where it comes from, and what it is made with. Not the page of Kirigami
// Addons: that needs KCoreAddons' data about an application, which Python lacks.
FormCard.FormCardPage {
    id: page

    topPadding: Sizes.pageTop + Sizes.cardPadding  // as above a heading
    title: i18n("About Keepsake")

    Card {
        FormCard.AbstractFormDelegate {
            Layout.fillWidth: true
            background: null
            contentItem: RowLayout {
                spacing: Kirigami.Units.gridUnit

                Image {
                    readonly property int side: Kirigami.Units.iconSizes.huge
                    Layout.preferredWidth: side
                    Layout.preferredHeight: side
                    source: Qt.resolvedUrl("../icons/keepsake.svg")
                    sourceSize.width: side
                    sourceSize.height: side
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: Kirigami.Units.smallSpacing

                    Kirigami.Heading {
                        Layout.fillWidth: true
                        text: "Keepsake " + backend.version
                        wrapMode: Text.Wrap
                    }
                    QQC2.Label {
                        Layout.fillWidth: true
                        text: i18n("A keepsake box for your Plasma desktop")
                        color: Kirigami.Theme.disabledTextColor
                        wrapMode: Text.Wrap
                    }
                }
            }
        }
        FormCard.FormTextDelegate {
            text: i18n("Copyright")
            description: "© 2026 amilias"
        }
        ExternalRow {
            text: i18n("License")
            description: i18n("GNU General Public License, version 3 or later")
            onClicked: Qt.openUrlExternally("https://www.gnu.org/licenses/gpl-3.0.html")
        }
    }

    Card {
        Layout.topMargin: Kirigami.Units.largeSpacing
        ExternalRow {
            icon.name: "internet-web-browser-symbolic"
            text: i18n("Project on GitHub")
            description: root.website
            onClicked: Qt.openUrlExternally(root.website)
        }
        ExternalRow {
            icon.name: "tools-report-bug"
            text: i18n("Report a bug")
            onClicked: Qt.openUrlExternally(root.website + "/issues/new?template=bug_report.yml")
        }
        ExternalRow {
            icon.name: "list-add"
            text: i18n("Report a missing setting")
            onClicked: Qt.openUrlExternally(root.website + "/issues/new?template=missing_setting.yml")
        }
    }

    CardHeader {
        title: i18n("Libraries in use")
    }
    Card {
        Repeater {
            model: backend.libraries(Array.from(Kirigami.Settings.information))
            delegate: ExternalRow {
                required property var modelData
                text: modelData.name
                description: modelData.url
                onClicked: Qt.openUrlExternally(modelData.url)
            }
        }
    }
}
