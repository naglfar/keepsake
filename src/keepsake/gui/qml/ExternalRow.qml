import QtQuick
import org.kde.kirigami as Kirigami
import org.kde.kirigamiaddons.formcard as FormCard

// A row that opens something in another application, such as a folder in the file manager. In
// place of the arrow of rows that lead to a page here, it has the sign KDE uses for links that
// leave an application.
FormCard.FormButtonDelegate {
    trailingLogo.source: mirrored ? "open-link-symbolic-rtl" : "open-link-symbolic"
    trailingLogo.implicitWidth: Kirigami.Units.iconSizes.small
    trailingLogo.implicitHeight: Kirigami.Units.iconSizes.small
}
