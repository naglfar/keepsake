import QtQuick
import QtQuick.Dialogs
import org.kde.kirigami as Kirigami

Kirigami.ApplicationWindow {
    id: root

    title: "Keepsake"
    width: Kirigami.Units.gridUnit * 42
    height: Kirigami.Units.gridUnit * 36
    minimumWidth: Kirigami.Units.gridUnit * 24
    minimumHeight: Kirigami.Units.gridUnit * 22

    pageStack.initialPage: HomePage {
        onSaveRequested: root.showSave()
        onRestoreRequested: openDialog.open()
    }
    // One page at a time: the flows are linear, and the start page is only a fork.
    pageStack.columnView.columnResizeMode: Kirigami.ColumnView.SingleColumn
    pageStack.globalToolBar.style: Kirigami.ApplicationHeaderStyle.ToolBar
    pageStack.globalToolBar.showNavigationButtons: Kirigami.ApplicationHeaderStyle.ShowBackButton

    function showSave() {
        root.pageStack.pop(root.pageStack.items[0])
        root.pageStack.push(Qt.resolvedUrl("SavePage.qml"))
    }

    function openBackup(file) {
        root.pageStack.pop(root.pageStack.items[0])
        root.pageStack.push(Qt.resolvedUrl("ReviewPage.qml"))
        backend.openArchive(file)
    }

    function goHome() {
        root.pageStack.pop(root.pageStack.items[0])
    }

    Connections {
        target: backend
        function onFailed(message) {
            root.showPassiveNotification(message, "long")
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
}
