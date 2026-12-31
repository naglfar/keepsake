"""The bridge between the QML pages and Keepsake's core.

Everything slow (reading the system, writing an archive, a restore) runs in a worker
thread; results come back as signals carrying plain data (dicts and lists), which QML
sees as JavaScript objects. The plan of an opened archive stays here, so the choices the
user makes in the page (changed defaults, store entries) are set on the real plan.
"""

import sys
import threading
import traceback
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from typing import Any, TypeVar

import PySide6
from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot, qVersion
from PySide6.QtGui import QDesktopServices, QFont, QGuiApplication

from keepsake import (
    added_files,
    apply,
    archive,
    backup_folder,
    fault,
    kcm_sources,
    kwin_addons,
    labels,
    manifest,
    operations,
    origin,
    paths,
    plasma,
    running,
    search_plugins,
    store,
    undo,
    views,
)
from keepsake import compare as comparing
from keepsake import plan as planning
from keepsake.i18n import i18n, i18nc, i18np
from keepsake.selection import UnknownCategoryError

T = TypeVar("T")


class Refused(Exception):
    """A request that cannot be done, with the reason for the user."""


EXPECTED = (
    Refused,
    added_files.AddedFilesError,
    archive.ArchiveError,
    manifest.ManifestError,
    UnknownCategoryError,
    OSError,
)
"""Failures that are about the user's files or choices, not faults of Keepsake: their
message is shown as it is."""


SAID = 4
"""How many reasons a message names at most."""


def _stopped_report(error: running.RestoreError) -> dict[str, Any]:
    """The result of a restore or an undo that stopped, also noted on the terminal. If it may
    be a fault of Keepsake's own, ``details`` has what to report."""
    report = operations.result_report(error.result)
    if isinstance(error.__cause__, EXPECTED):
        print(f"keepsake-gui: stopped: {error}", file=sys.stderr)
    else:
        traceback.print_exc()
        report["details"] = fault.details(error, plasma.version())
    return report


class Backend(QObject):
    busyChanged = Signal()
    progressChanged = Signal()
    lastSaveChanged = Signal()
    lastRestoreChanged = Signal()

    systemReady = Signal("QVariant")
    saved = Signal(str, str)
    planReady = Signal("QVariant")
    restored = Signal("QVariant")
    undone = Signal("QVariant")
    addedChanged = Signal("QVariant", str)
    """What the user has added by now, and what to say about the change."""
    addingAsks = Signal("QVariant")
    """What of the chosen files is only added with the user's consent."""
    failed = Signal(str)
    # A fault of Keepsake's own, with what to report about it.
    faulted = Signal(str)

    # Emitted from worker threads; Qt queues them to the GUI thread.
    _progress = Signal(str, int, int)
    _restoring = Signal(str, float)
    """A restore's step and where it has got to on one bar across the whole restore."""
    _finished = Signal(object)
    """A worker's result, as a call that takes it over in the GUI thread."""
    _done = Signal()

    def __init__(self, small_font: QFont | None = None) -> None:
        """``small_font``: for small text, where Kirigami does not know the user's."""
        super().__init__()
        self._small_font = small_font
        self._busy = False
        self._step = ""
        self._fraction = -1.0
        self._archive: archive.Archive | None = None
        self._plan: planning.Plan | None = None
        self._overall = False
        self._writes = False
        self._system: operations.SaveJob | None = None
        self._to_add: list[added_files.Found] = []
        self._classifier: origin.Classifier | None = None
        self._excluded: set[str] = set()
        self._labels: labels.Labels | None = None
        self._labels_lock = threading.Lock()
        self._path: Path | None = None
        self._comparing = False
        self._own: tuple[planning.Plan, dict[str, Any]] | None = None
        """The open backup's plan against the user's system and its view, kept while comparing."""
        self._entries: dict[str, dict[str, Any]] = {}
        """systemEntries() by category: QML asks again for every search and page."""
        self._last_save: dict[str, Any] | None = None
        self._last_save_read = False
        """lastSave is read once, and again after a save."""
        self._last_restore: dict[str, Any] | None = None
        self._last_restore_read = False
        """lastRestore likewise, and again after a restore or an undo."""
        self._progress.connect(self._on_progress)
        self._restoring.connect(self._on_restoring)
        self._finished.connect(lambda take_over: take_over())
        self._done.connect(self._on_done)

    @property
    def must_finish(self) -> bool:
        """A restore or a save is under way: the Plasma shell may be stopped and files half
        written, so Keepsake must not quit before it's done."""
        return self._busy and self._writes

    # -- state shown in the pages -------------------------------------------------------

    @Property(bool, notify=busyChanged)
    def busy(self) -> bool:
        return self._busy

    @Property(str, notify=progressChanged)
    def step(self) -> str:
        return self._step

    @Property(float, notify=progressChanged)
    def fraction(self) -> float:
        """Between 0 and 1, or -1 when the current step cannot be counted."""
        return self._fraction

    @Property("QVariant", notify=lastSaveChanged)
    def lastSave(self) -> dict[str, Any] | None:
        if not self._last_save_read:
            self._last_save, self._last_save_read = views.last_save(), True
        return self._last_save

    @Property("QVariant", notify=lastRestoreChanged)
    def lastRestore(self) -> dict[str, Any] | None:
        """The latest restore, layout change or undo, and what undoing it would change."""
        if not self._last_restore_read:
            self._last_restore, self._last_restore_read = views.last_restore(), True
        return self._last_restore

    @Property(str, constant=True)
    def backupsFolder(self) -> str:
        """Where the automatic backups are, to read."""
        return paths.short(backup_folder.all_in(paths.state_home()))

    @Property("QVariant", constant=True)
    def categories(self) -> list[dict[str, Any]]:
        return views.categories()

    @Property("QVariant", constant=True)
    def smallFont(self) -> QFont | None:
        return self._small_font

    @Property(str, constant=True)
    def suggestedName(self) -> str:
        return str(Path.home() / f"plasma-{date.today().isoformat()}{archive.SUFFIX}")

    # -- this system --------------------------------------------------------------------

    @Slot()
    def loadSystem(self) -> None:
        """Read what a backup of everything would contain: the browsable "this system"."""

        def work() -> tuple[operations.SaveJob, origin.Classifier, dict[str, Any]]:
            # The names of settings come from System Settings' modules, which takes as
            # long as reading the settings themselves: both at once.
            with ThreadPoolExecutor(max_workers=1) as other:
                names = other.submit(self._load_labels)
                job = operations.prepare_save(None)
                classifier = views.classifier()
                names.result()  # raises what loading them raised
            return job, classifier, views.shown(views.system_view(job, classifier))

        def then(found: tuple[operations.SaveJob, origin.Classifier, dict[str, Any]]) -> None:
            job, classifier, view = found
            self._system, self._classifier, self._entries = job, classifier, {}
            self.systemReady.emit(view)

        self._run(i18n("Reading your settings"), work, then)

    @Slot(str, result="QVariant")
    def systemEntries(self, category: str) -> dict[str, Any]:
        """The settings of a category on this system: one row per key, and its folders."""
        if self._system is None:
            return {"rows": [], "data": []}
        if category not in self._entries:
            entries = views.system_entries(self._system, self._classifier, self._labels, category)
            self._entries[category] = views.shown(entries)
        return self._entries[category]

    # -- files the user adds ------------------------------------------------------------

    @Property(str, constant=True)
    def settingsFolder(self) -> str:
        """Where to begin choosing them: it is hidden, and has the settings of most programs."""
        return QUrl.fromLocalFile(str(paths.config_home())).toString()

    @Slot("QVariant")
    def addFiles(self, locations: list[str]) -> None:
        """Add those that can be, and ask for consent to the others that need it
        (``addingAsks``, then ``confirmAdding``)."""
        given = [paths.short(Path(_local(x))) for x in _ids(locations) or []]
        plain: list[added_files.Found] = []
        asks: list[added_files.Found] = []

        def work() -> tuple[list[added_files.Found] | None, str]:
            found, already, refused = operations.look_at_new(given, operations.load_manifest())
            left_out = refused + already
            said = "\n".join(left_out[:SAID])
            if (more := len(left_out) - SAID) > 0:
                said += "\n" + i18np("… and {n} more", "… and {n} more", more)
            for file in found:
                (asks if file.asks else plain).append(file)
            return self._add(plain) if plain else None, said

        def then(result: tuple[list[added_files.Found] | None, str]) -> None:
            now, said = result
            if now is not None:
                self._show_added(now, "\n".join(filter(None, (_added_text(plain), said))))
            elif said:
                self.failed.emit(views.shown(said))
            if asks:
                self._to_add = asks
                self.addingAsks.emit(views.shown(views.added_rows(asks)))

        self._run(i18n("Looking at the files"), work, then)

    @Slot()
    def confirmAdding(self) -> None:
        found, self._to_add = self._to_add, []
        if found:
            self._run(
                i18n("Looking at the files"),
                lambda: self._add(found),
                lambda now: self._show_added(now, _added_text(found)),
            )

    @Slot(str)
    def dropFile(self, path: str) -> None:
        """No longer save it. ``path``: as the page has it (``~/…``)."""
        if self._system is None or self._busy:
            return
        gone = {f.path for f in self._system.added if views.shown(f.shown) == path}
        try:
            operations.drop_files(gone)
        except EXPECTED as error:
            self.failed.emit(running.describe(error))
            return
        left = [f for f in self._system.added if f.path not in gone]
        said = i18n("{path} is no longer saved. The files themselves stay.", path=path)
        self._show_added(left, said)

    @staticmethod
    def _add(found: list[added_files.Found]) -> list[added_files.Found]:
        operations.add_files(found)
        now = added_files.listed(paths.config_home())
        return operations.look_at_added(now, operations.load_manifest())

    def _show_added(self, now: list[added_files.Found], said: str) -> None:
        if self._system is not None:
            self._system.added = now
        self.addedChanged.emit(views.shown(views.added_rows(now)), views.shown(said))

    # -- save ---------------------------------------------------------------------------

    @Slot(str, result=str)
    def replacedBy(self, target: str) -> str:
        """The name of the backup that saving as ``target`` would replace unasked, if any."""
        found = operations.unasked_target(_local(target))
        return views.shown(found.name) if found else ""

    @Slot("double", result=str)
    def sizeText(self, size: float) -> str:
        return operations.size_text(int(size))

    @Slot(str, "QVariant", bool, "QVariant")
    def save(self, target: str, categories: list[str], bundle: bool, leave_out: list[str]) -> None:
        """``leave_out``: which of ``operations.FILE_SORTS``."""
        chosen, without = _ids(categories), _ids(leave_out) or []
        path = operations.archive_path(_local(target))

        def work() -> int:
            job = operations.prepare_save(chosen, bundle_store=bundle, leave_out=without)
            if job.empty:
                raise Refused(i18n("Nothing to save in the chosen categories."))
            self._progress.emit(i18n("Writing the backup"), 0, 0)
            operations.write_save(job, path, force=True)
            return path.stat().st_size

        def then(size: int) -> None:
            self._last_save_read = False
            self.lastSaveChanged.emit()
            self.saved.emit(str(path), operations.size_text(size))

        self._run(i18n("Saving"), work, then, writes_backup=True)

    # -- restore ------------------------------------------------------------------------

    @Slot(str)
    def openArchive(self, source: str) -> None:
        path = Path(_local(source))

        def work() -> tuple[archive.Archive, planning.Plan, dict[str, Any]]:
            opened = archive.Archive(path)
            try:
                plan, detected = operations.compute_plan(opened)
                plan.take_added()
                report = operations.plan_report(plan, opened, detected)
                view = views.plan_view(report, plan, path, self._load_labels())
            except BaseException:
                opened.close()
                raise
            return opened, plan, views.shown(view)

        def then(found: tuple[archive.Archive, planning.Plan, dict[str, Any]]) -> None:
            opened, plan, view = found
            self._close()
            self._archive, self._plan, self._path, self._own = opened, plan, path, (plan, view)
            self._excluded = set(plan.left_out)
            self.planReady.emit(view)

        self._run(i18n("Reading the backup"), work, then)

    @Slot(str)
    def compareWith(self, source: str) -> None:
        """Show the open backup against another one instead of this system: read only."""
        path = Path(_local(source))
        opened, own = self._archive, self._path
        if opened is None or own is None:
            self.failed.emit(i18n("Open a backup to compare it with another one."))
            return

        def work() -> tuple[planning.Plan, dict[str, Any]]:
            with archive.Archive(path) as base:
                found = comparing.compare(opened, base)
                report = operations.comparison_report(found, opened, base)
            view = views.plan_view(report, found.plan, own, self._load_labels(), base=path)
            return found.plan, views.shown(view)

        def then(found: tuple[planning.Plan, dict[str, Any]]) -> None:
            # Only once it worked: on failure the backup is still shown against this
            # system, as the page goes back to it.
            self._plan, self._comparing = found[0], True
            self.planReady.emit(found[1])

        self._run(i18n("Comparing the backups"), work, then)

    @Slot()
    def stopComparing(self) -> None:
        """Back to the open backup against the system: the plan from before comparing,
        not read and computed again (seconds, for a backup with an icon theme). As the
        page starts over with a plan, so does the plan: no decisions, nothing left out by the user,
        nothing to install from the backup."""
        if self._own is None:
            if self._path is not None:
                self.openArchive(str(self._path))
            return
        plan, view = self._own
        for decision in plan.decisions:
            decision.choice = None
        for entry in plan.store:
            entry.install = False
        for file in plan.kept_files:
            file.take_file(False)
        plan.take_system_specific(False)
        plan.make_folders(False)
        plan.take_added()
        self._plan, self._comparing, self._excluded = plan, False, set(plan.left_out)
        self.planReady.emit(view)

    @Slot(str, bool)
    def setCategoryRestored(self, category: str, restored: bool) -> None:
        if restored:
            self._excluded.discard(category)
        else:
            self._excluded.add(category)

    @Slot()
    def closeArchive(self) -> None:
        self._close()

    @Slot(int, str)
    def setDecision(self, index: int, choice: str) -> None:
        decisions = self._plan.decisions if self._plan is not None else []
        if 0 <= index < len(decisions) and choice in ("keep", "adopt"):
            decisions[index].choice = "keep" if choice == "keep" else "adopt"

    @Slot(int, bool)
    def setInstall(self, index: int, install: bool) -> None:
        entries = self._plan.store if self._plan is not None else []
        if 0 <= index < len(entries) and entries[index].status == "bundled":
            entries[index].install = install

    @Slot(str, bool)
    def setFileTaken(self, path: str, take: bool) -> None:
        """``path``: of a file that a setting names, as the plan has it (``~/…``)."""
        for file in self._plan.kept_files if self._plan is not None else []:
            if views.shown(file.path) == path:
                file.take_file(take)

    @Slot(str, bool)
    def setAddedTaken(self, path: str, take: bool) -> None:
        """Whether to restore something the user had added; ``path`` as the page has it."""
        for added in self._plan.added if self._plan is not None else []:
            if views.shown(added.shown) == path:
                added.take = take

    @Slot(str, bool)
    def setSystemSpecific(self, category: str, take: bool) -> None:
        """Whether to restore the settings of a category that only fit another system."""
        if self._plan is not None:
            self._plan.take_system_specific(take, category)

    @Slot(str, bool)
    def setFoldersMade(self, category: str, make: bool) -> None:
        """Whether to make the folders that settings of a category name and that are missing."""
        if self._plan is not None:
            self._plan.make_folders(make, category)

    @Slot(int)
    def showInDiscover(self, index: int) -> None:
        entries = self._plan.store if self._plan is not None else []
        if 0 <= index < len(entries):
            item = entries[index].item
            if not store.open_in_discover(item):
                QDesktopServices.openUrl(QUrl(item.web_url))

    @Slot()
    def restore(self) -> None:
        plan, opened = self._plan, self._archive
        # The page already shows the restore as under way: never leave it waiting.
        if plan is None or opened is None:
            self.failed.emit(i18n("Open a backup to restore it."))
            return
        if self._comparing:
            self.failed.emit(i18n("Stop comparing to restore this backup."))
            return

        plan = plan.without(self._excluded)  # the shown plan stays as it is

        def work() -> dict[str, Any]:
            try:
                result = apply.execute(
                    plan,
                    opened,
                    paths.state_home(),
                    data_home=paths.data_home(),
                    progress=self._restore_progress,
                    installer_pause=2.0,
                )
            except running.RestoreError as error:
                # The restore stopped with only some files written. The relevant information
                # is shown on the result page (which files, and where their earlier versions are)
                return views.shown(_stopped_report(error))
            return views.shown(operations.result_report(result))

        self._run(i18nc("under way", "Restoring"), work, self.restored.emit, writes_system=True)

    # -- undo ---------------------------------------------------------------------------

    @Slot(result="QVariant")
    def restores(self) -> list[dict[str, Any]]:
        """The automatic backups, for the page that lists them."""
        return views.shown(views.restores())

    @Slot()
    def openBackups(self) -> None:
        """Show the folder of all automatic backups in the file manager. It is made if there
        was no restore yet, as the start page already offers it then."""
        try:
            folder = backup_folder.make_all_in(paths.state_home())
        except OSError as error:
            self.failed.emit(running.describe(error))
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    @Property(str, constant=True)
    def version(self) -> str:
        return fault.version()

    @Slot("QVariantList", result="QVariant")
    def libraries(self, information: list[str]) -> list[dict[str, str]]:
        """What Keepsake is made with, for the page about it."""
        return views.libraries(information, qVersion(), PySide6.__version__)

    @Slot(str)
    def copyText(self, text: str) -> None:
        QGuiApplication.clipboard().setText(text)

    @Slot(str, result="QVariant")
    def undoView(self, folder: str) -> dict[str, Any] | None:
        """What undoing the restore backed up in ``folder`` would change; None if it is
        not a valid Keepsake backup."""
        found = self._backup_folder(folder)
        return views.undo_view(found) if found else None

    @Slot(str)
    def undo(self, folder: str) -> None:
        """Undo the restore (or layout change, or undo) backed up in ``folder``."""
        found = self._backup_folder(folder)
        if found is None:
            self.failed.emit(i18n("{path} is not a Keepsake backup folder.", path=folder))
            return

        def work() -> dict[str, Any]:
            plan = undo.plan_undo(found, Path.home())
            if plan.empty():
                raise Refused(i18n("There is nothing left to undo here."))
            try:
                result = undo.undo(
                    plan,
                    paths.state_home(),
                    data_home=paths.data_home(),
                    progress=self._restore_progress,
                )
            except running.RestoreError as error:
                # As for a restore: the result page says what was written.
                return views.shown(_stopped_report(error))
            return views.shown(operations.result_report(result))

        self._run(i18nc("under way", "Undoing"), work, self.undone.emit, writes_system=True)

    @staticmethod
    def _backup_folder(folder: str) -> Path | None:
        """``folder`` if it is a Keepsake backup folder."""
        wanted = Path(_local(folder))
        return wanted if wanted in backup_folder.backups(paths.state_home()) else None

    # -- plumbing -----------------------------------------------------------------------

    def _run(
        self,
        step: str,
        work: Callable[[], T],
        then: Callable[[T], None],
        *,
        writes_system: bool = False,
        writes_backup: bool = False,
    ) -> None:
        """``work`` in a worker thread, then ``then`` with its result in the GUI thread:
        only there does the backend's state change, never while QML may read it.

        ``writes_system`` marks a restore or an undo: its progress is one bar across all
        steps. For this and for ``writes_backup``, quitting Python waits for the worker rather
        than ending it halfway (a daemon thread is simply dropped).

        Only one thing runs at a time: while busy, this does nothing. The pages check that
        before they show anything as under way (``idle()`` in Main.qml)."""
        if self._busy:
            return
        self._overall = writes_system
        self._writes = writes_system or writes_backup
        self._set_busy(True)
        self._fraction = 0.0 if self._overall else -1.0
        self._on_progress(step, 0, 0)

        def guarded() -> None:
            try:
                result = work()
            except EXPECTED as error:  # a damaged archive, a full disk: said as it is
                self.failed.emit(running.describe(error))
            except Exception as error:  # a fault of Keepsake's own
                traceback.print_exc()
                self.faulted.emit(views.shown(fault.details(error, plasma.version())))
            else:
                self._finished.emit(lambda: then(result))
            finally:
                self._done.emit()

        threading.Thread(target=guarded, daemon=not self._writes).start()

    def _on_progress(self, step: str, done: int, total: int) -> None:
        self._step = step
        self._fraction = done / total if total else -1.0
        self.progressChanged.emit()

    def _restore_progress(
        self, step: running.Step, done: int, total: int, detail: str = ""
    ) -> None:
        """A restore's or undo's progress, in the worker thread: handed on to the GUI thread."""
        start, end = step.span
        where = start + (end - start) * (done / total if total else 0.0)
        self._restoring.emit(step.text(detail), where)

    def _on_restoring(self, step: str, where: float) -> None:
        self._step = step
        self._fraction = max(self._fraction, where)  # never moving backwards
        self.progressChanged.emit()

    def _on_done(self) -> None:
        if self._overall:
            # A restore or an undo, even one that failed, may have left a backup folder.
            self._last_restore_read = False
            self.lastRestoreChanged.emit()
        self._overall = False
        self._set_busy(False)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.busyChanged.emit()

    def _load_labels(self) -> labels.Labels:
        """Names of settings as this system's System Settings shows them; read once."""
        with self._labels_lock:
            if self._labels is None:
                self._labels = self._read_labels()
        return self._labels

    @staticmethod
    def _read_labels() -> labels.Labels:
        return labels.Labels(
            kcm_sources.read(), addons=kwin_addons.read(), search_plugins=search_plugins.read()
        )

    def _close(self) -> None:
        if self._archive is not None:
            self._archive.close()
        self._archive = self._plan = self._own = None
        self._comparing = False
        self._excluded = set()


def _added_text(found: list[added_files.Found]) -> str:
    return i18np(
        "Added. It is part of each backup from now on.",
        "Added. They are part of each backup from now on.",
        len(found),
    )


def _ids(value: Any) -> list[str] | None:
    """A JavaScript array from QML (a QJSValue) as a list of strings; None when empty."""
    if hasattr(value, "toVariant"):
        value = value.toVariant()
    return [str(v) for v in value or []] or None


def _local(location: str) -> str:
    """QML hands over URLs (``file:///…``); plain paths are accepted too."""
    url = QUrl(location)
    return url.toLocalFile() if url.isLocalFile() else location
