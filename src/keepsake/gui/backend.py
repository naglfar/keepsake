"""The bridge between the QML pages and Keepsake's core.

Everything slow (reading the system, writing an archive, a restore) runs in a worker
thread; results come back as signals carrying plain data (dicts and lists), which QML
sees as JavaScript objects. The plan of an opened archive stays here, so the choices the
user makes in the page (changed defaults, store entries) are set on the real plan.
"""

import threading
import traceback
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot

from keepsake import (
    apply,
    archive,
    kcm_sources,
    kxmlgui,
    labels,
    launchers,
    migrations,
    operations,
    origin,
    paths,
    store,
)
from keepsake import compare as comparing
from keepsake import known as components
from keepsake import plan as planning
from keepsake.kconfig.escape import printable

# Where each restore step sits in one progress across the whole restore; writing files is
# by far the longest part.
RESTORE_STEPS = {
    "Backing up the files that change": (0.0, 0.03),
    "Stopping the Plasma shell": (0.03, 0.06),
    "Writing settings": (0.06, 0.1),
    "Writing files": (0.1, 0.88),
    "Updating launcher favourites": (0.88, 0.9),
    "Starting the Plasma shell": (0.9, 0.95),
    "Starting the installer of": (0.95, 0.97),
    "Telling running applications": (0.97, 1.0),
}


class Backend(QObject):
    busyChanged = Signal()
    progressChanged = Signal()
    lastSaveChanged = Signal()

    systemReady = Signal("QVariant")
    savePreviewReady = Signal("QVariant")
    saved = Signal(str, str)
    planReady = Signal("QVariant")
    restored = Signal("QVariant")
    failed = Signal(str)

    # Emitted from worker threads; Qt queues them to the GUI thread.
    _progress = Signal(str, int, int)
    _done = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._busy = False
        self._step = ""
        self._fraction = -1.0
        self._archive: archive.Archive | None = None
        self._plan: planning.Plan | None = None
        self._overall = False
        self._system: operations.SaveJob | None = None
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
        self._progress.connect(self._on_progress)
        self._done.connect(self._on_done)

    @property
    def restoring(self) -> bool:
        """A restore is under way: the Plasma shell may be stopped and files half written,
        so Keepsake must not quit before it's done."""
        return self._busy and self._overall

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
            self._last_save, self._last_save_read = self._read_last_save(), True
        return self._last_save

    def _read_last_save(self) -> dict[str, Any] | None:
        record = operations.last_save()
        if record is None:
            return None
        from datetime import datetime

        created = datetime.fromisoformat(record["created"]).astimezone()
        return {
            "path": record["path"],
            "name": Path(record["path"]).name,
            "folder": str(Path(record["path"]).parent),
            "when": created.strftime("%Y-%m-%d %H:%M"),
            "size": _size(record["size"]),
        }

    @Property("QVariant", constant=True)
    def categories(self) -> list[dict[str, Any]]:
        return [
            {"id": c.id, "title": c.title, "description": c.description, "section": c.section}
            for c in operations.load_manifest().categories
        ]

    @Property(str, constant=True)
    def suggestedName(self) -> str:
        from datetime import date

        return str(Path.home() / f"plasma-{date.today().isoformat()}{archive.SUFFIX}")

    # -- this system --------------------------------------------------------------------

    @Slot()
    def loadSystem(self) -> None:
        """Read what a backup of everything would contain: the browsable "this system"."""

        def work() -> None:
            # The names of settings come from System Settings' modules, which takes as
            # long as reading the settings themselves: both at once.
            with ThreadPoolExecutor(max_workers=1) as other:
                names = other.submit(self._load_labels)
                job = operations.prepare_save(None)
                classifier = _classifier(job)
                names.result()  # raises what loading them raised
            self._system, self._classifier = job, classifier
            self._entries = {}
            self.systemReady.emit(_shown(_system_view(job, classifier)))

        self._run("Reading your settings", work)

    @Slot(str, result="QVariant")
    def systemEntries(self, category: str) -> dict[str, Any]:
        """The settings of a category on this system: one row per key, and its folders."""
        if self._system is None:
            return {"keys": [], "data": []}
        if category not in self._entries:
            self._entries[category] = self._system_entries(category)
        return self._entries[category]

    def _system_entries(self, category: str) -> dict[str, Any]:
        assert self._system is not None
        sections = {c.id: c.section for c in operations.load_manifest().categories}
        keys = []
        for item in self._system.selection.config:
            if item.category != category:
                continue
            for group in item.document.groups():
                for (key, locale), entry in item.document.entries(group).items():
                    if entry.deleted:
                        continue
                    verdict = (
                        self._classifier.classify(item.file, group, key, locale, entry.value)
                        if self._classifier
                        else origin.Verdict("unknown")
                    )
                    row = {
                        "file": item.file,
                        "group": "][".join(group) or "(top)",
                        "key": key + (f"[{locale}]" if locale else ""),
                        "value": _display(item.file, entry.value),
                        "origin": verdict.origin,
                        "note": verdict.note,
                    }
                    found = _label(self._labels, sections, item.category, item.file, key)
                    if found is not None:
                        row["label"], row["where"] = found.text, found.where
                        row["valueText"] = found.value(entry.value)
                    keys.append(row)
        folders = [d.path for d in self._system.selection.data if d.category == category]
        for shortcut in kxmlgui.in_folders(paths.data_home(), folders):
            keys.append(
                {
                    "file": shortcut.file,
                    "group": "Shortcuts",
                    "key": shortcut.action,
                    "value": shortcut.shortcut.replace(";", " /").strip(" /") or "none",
                    "origin": "changed",
                    "note": "shortcut in the application",
                }
            )
        data = [
            {"path": d.path, "files": d.files, "size": _size(d.size)}
            for d in self._system.selection.data
            if d.category == category
        ]
        return _shown({"keys": keys, "data": data})

    # -- save ---------------------------------------------------------------------------

    @Slot("QVariant", bool)
    def previewSave(self, categories: list[str], bundle: bool) -> None:
        chosen = _ids(categories)

        def work() -> None:
            job = operations.prepare_save(chosen, bundle_store=bundle)
            self.savePreviewReady.emit(_shown(_save_view(job)))

        self._run("Looking at your settings", work)

    @Slot(str, "QVariant", bool)
    def save(self, target: str, categories: list[str], bundle: bool) -> None:
        chosen = _ids(categories)
        path = operations.archive_path(_local(target))

        def work() -> None:
            job = operations.prepare_save(chosen, bundle_store=bundle)
            if job.empty:
                raise ValueError("Nothing to save in the chosen categories.")
            self._progress.emit("Writing the backup", 0, 0)
            operations.write_save(job, path, force=True)
            self.saved.emit(str(path), _size(path.stat().st_size))
            self._last_save_read = False
            self.lastSaveChanged.emit()

        self._run("Saving", work)

    # -- restore ------------------------------------------------------------------------

    @Slot(str)
    def openArchive(self, source: str) -> None:
        path = Path(_local(source))

        def work() -> None:
            self._close()
            opened = archive.Archive(path)
            try:
                plan, detected = operations.compute_plan(opened)
            except BaseException:
                opened.close()
                raise
            self._archive, self._plan, self._path = opened, plan, path
            view = _plan_view(plan, opened, detected, path)
            _label_plan(view, self._load_labels())
            shown = _shown(view)
            self._own = (plan, shown)
            self.planReady.emit(shown)

        self._run("Reading the backup", work)

    @Slot(str)
    def compareWith(self, source: str) -> None:
        """Show the open backup against another one instead of this system: read only."""
        path = Path(_local(source))
        opened, own = self._archive, self._path
        if opened is None or own is None:
            return

        def work() -> None:
            with archive.Archive(path) as base:
                found = comparing.compare(opened, base)
                self._plan, self._comparing = found.plan, True
                view = _plan_view(found.plan, opened, base.meta.get("plasma"), own)
                view["base"] = {
                    "file": path.name,
                    "created": base.meta.get("created") or "",
                    "plasma": base.meta.get("plasma") or "unknown",
                    "onlyIn": [_title(c) for c in found.only_in_base],
                    "store": [i.name for i in found.store_only_in_base],
                }
            _label_plan(view, self._load_labels())
            self.planReady.emit(_shown(view))

        self._run("Comparing the backups", work)

    @Slot()
    def stopComparing(self) -> None:
        """Back to the open backup against the system: the plan from before comparing,
        not read and computed again (seconds, for a backup with an icon theme). As the
        page starts over with a plan, so does the plan: no decisions, nothing left out."""
        if self._own is None:
            if self._path is not None:
                self.openArchive(str(self._path))
            return
        plan, view = self._own
        for decision in plan.decisions:
            decision.choice = None
        self._plan, self._comparing, self._excluded = plan, False, set()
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
        if self._plan is not None and choice in ("keep", "adopt"):
            self._plan.decisions[index].choice = choice  # type: ignore[assignment]

    @Slot(int, bool)
    def setInstall(self, index: int, install: bool) -> None:
        if self._plan is not None and self._plan.store[index].status == "bundled":
            self._plan.store[index].install = install

    @Slot(int)
    def showInDiscover(self, index: int) -> None:
        if self._plan is not None:
            item = self._plan.store[index].item
            if not store.open_in_discover(item):
                from PySide6.QtGui import QDesktopServices

                QDesktopServices.openUrl(QUrl(item.web_url))

    @Slot()
    def restore(self) -> None:
        plan, opened = self._plan, self._archive
        if plan is None or opened is None or self._comparing:
            return

        _leave_out(plan, self._excluded)

        def work() -> None:
            try:
                result = apply.execute(
                    plan,
                    opened,
                    paths.state_home(),
                    data_home=paths.data_home(),
                    progress=lambda step, done, total: self._progress.emit(step, done, total),
                    installer_pause=2.0,
                )
            except apply.RestoreError as error:
                # The restore stopped with only some files written. The relevant information
                # is shown on the result page (which files, and where their earlier versions are)
                traceback.print_exc()
                result = error.result
            self.restored.emit(_shown(operations.result_report(result)))

        self._overall = True
        self._run("Restoring", work, finish=True)

    # -- plumbing -----------------------------------------------------------------------

    def _run(self, step: str, work: Callable[[], None], *, finish: bool = False) -> None:
        """``work`` in a worker thread. With ``finish``, quitting Python waits for it
        rather than ending it halfway (a daemon thread is simply dropped)."""
        if self._busy:
            return
        self._set_busy(True)
        self._fraction = 0.0 if self._overall else -1.0
        self._on_progress(step, 0, 0)

        def guarded() -> None:
            try:
                work()
            except Exception as error:  # shown to the user, not swallowed
                traceback.print_exc()
                self.failed.emit(str(error) or type(error).__name__)
            finally:
                self._done.emit()

        threading.Thread(target=guarded, daemon=not finish).start()

    def _on_progress(self, step: str, done: int, total: int) -> None:
        self._step = step
        if self._overall:
            # One bar across the whole restore, never moving backwards.
            span = next((v for k, v in RESTORE_STEPS.items() if step.startswith(k)), None)
            if span is not None:
                start, end = span
                part = done / total if total else 0.0
                self._fraction = max(self._fraction, start + (end - start) * part)
        else:
            self._fraction = done / total if total else -1.0
        self.progressChanged.emit()

    def _on_done(self) -> None:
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
        found = kcm_sources.read()
        translate = labels.Translator()
        names = {
            module: kcm_sources.name(entry, translate.languages)
            for module, entry in (found.get("names") or {}).items()
            if isinstance(entry, dict)
        }
        return labels.Labels(found.get("qml") or {}, names, translate)

    def _close(self) -> None:
        if self._archive is not None:
            self._archive.close()
        self._archive = self._plan = self._own = None
        self._comparing = False
        self._excluded = set()


def _leave_out(plan: planning.Plan, excluded: set[str]) -> None:
    """Drop the categories the user switched off from the plan before it is carried out."""
    if not excluded:
        return
    plan.config = [c for c in plan.config if c.category not in excluded]
    plan.data = [d for d in plan.data if d.category not in excluded]
    plan.decisions = [d for d in plan.decisions if d.category not in excluded]
    favourites = {c.id for c in operations.load_manifest().categories if c.favourites}
    if favourites & excluded:
        plan.favourites = None
    if plan.migrations is not None:
        migrations.leave_out(plan.migrations, excluded, "panels")


def _title(category: str) -> str:
    titles = {c.id: c.title for c in operations.load_manifest().categories}
    return titles.get(category, category)


def _label(
    found: labels.Labels | None, sections: dict[str, str], category: str, file: str, key: str
) -> labels.Label | None:
    """System Settings' name for a Plasma setting; applications have their own dialogs,
    and shortcuts are named by their actions."""
    if found is None or sections.get(category) != "plasma" or file == origin.SHORTCUTS:
        return None
    return found.get(key)


def _label_plan(view: dict[str, Any], found: labels.Labels) -> None:
    """Add System Settings' names to the plan's changes and decisions."""
    sections = {c.id: c.section for c in operations.load_manifest().categories}
    for config in view["config"]:
        for change in config["changes"]:
            label = _label(found, sections, config["category"], config["file"], change["key"])
            if label is not None:
                change["label"], change["where"] = label.text, label.where
                change["toText"], change["fromText"] = (
                    label.value(change["to"]),
                    label.value(change["from"]),
                )
    for decision in view["decisions"]:
        label = _label(found, sections, decision["category"], decision["file"], decision["key"])
        if label is not None:
            decision["label"], decision["where"] = label.text, label.where
            decision["oldText"] = label.value(decision["old_default"])
            decision["newText"] = label.value(decision["new_default"])


def _shown(view: Any) -> Any:
    """A view for QML with bytes that are not UTF-8 written as ``\\xNN``: Qt would drop
    them without a word, and a value would look other than it is."""
    if isinstance(view, str):
        return printable(view)
    if isinstance(view, dict):
        return {_shown(k): _shown(v) for k, v in view.items()}
    if isinstance(view, list | tuple):
        return [_shown(v) for v in view]
    return view


def _display(file: str, value: str) -> str:
    """Shortcuts are stored as "active,default,name"; the active keys are what matters."""
    if file == origin.SHORTCUTS:
        parts = value.split(",", 2)
        if len(parts) == 3:
            return parts[0]
    return value


def _classifier(job: operations.SaveJob) -> origin.Classifier:
    """Origins of this system's values: its defaults, its kdeglobals, its colour schemes."""
    from keepsake import defaults
    from keepsake.kconfig import KConfigFile

    path = paths.config_home() / origin.GLOBALS
    current = KConfigFile.read(path) if path.is_file() else None
    every_default = defaults.load(paths.data_dirs())
    known = {
        file: {
            group: {key: {"value": d.value, "type": d.type} for key, d in keys.items() if d}
            for group, keys in groups.items()
        }
        for file, groups in every_default.items()
    }
    return origin.Classifier(
        known,
        current,
        origin.scheme_finder(paths.data_dirs()),
        components.defaults(components.installed()),
    )


def _system_view(job: operations.SaveJob, classifier: origin.Classifier) -> dict[str, Any]:
    """This system at a glance, for the sidebar and the overview."""
    from keepsake import favourites, paths, plasma

    summary = operations.save_summary(job)
    loaded = operations.load_manifest()
    categories = []
    installed = launchers.desktop_ids(paths.data_dirs())
    for category in loaded.categories:
        content = summary["categories"].get(category.id, {"config": {}, "data": {}})
        app_shortcuts = len(
            kxmlgui.in_folders(
                paths.data_home(),
                [d.path for d in job.selection.data if d.category == category.id],
            )
        )
        origins: dict[str, int] = {}
        for c in job.selection.config:
            if c.category != category.id:
                continue
            for group in c.document.groups():
                for (key, locale), entry in c.document.entries(group).items():
                    if not entry.deleted:
                        kind = classifier.classify(c.file, group, key, locale, entry.value).origin
                        origins[kind] = origins.get(kind, 0) + 1
        keys = sum(origins.values())
        files = sum(info["files"] for info in content["data"].values())
        size = sum(info["size"] for info in content["data"].values())
        count = len(job.favourites or []) if category.favourites else keys + app_shortcuts
        categories.append(
            {
                "id": category.id,
                "title": category.title,
                "description": category.description,
                "keys": count,
                "changed": len(job.favourites or [])
                if category.favourites
                else origins.get("changed", 0) + app_shortcuts,
                "unknown": 0 if category.favourites else origins.get("unknown", 0),
                "section": category.section,
                "installed": not category.apps or any(a in installed for a in category.apps),
                "configFiles": list(content["config"]),
                "files": files,
                "size": _size(size),
            }
        )
    screens = plasma.screens() or []
    activities = plasma.activities(paths.config_home())
    return {
        "plasma": job.detected,
        "categories": categories,
        "favourites": favourites.apps(job.favourites or []),
        "store": [
            {"name": i.name, "kind": i.kind, "version": i.version, "url": i.url, "web": i.web_url}
            for i in job.from_store
        ],
        "screens": [s.get("label") or s.get("name") for s in screens],
        "activities": list((activities.get("ids") or {}).values()),
    }


def _ids(value: Any) -> list[str] | None:
    """A JavaScript array from QML (a QJSValue) as a list of strings; None when empty."""
    if hasattr(value, "toVariant"):
        value = value.toVariant()
    return [str(v) for v in value or []] or None


def _local(location: str) -> str:
    """QML hands over URLs (``file:///…``); plain paths are accepted too."""
    url = QUrl(location)
    return url.toLocalFile() if url.isLocalFile() else location


def _count(number: int, word: str) -> str:
    return f"{number} {word}" + ("" if number == 1 else "s")


def _size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KiB", "MiB"):
        if value < 1024:
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GiB"


def _save_view(job: operations.SaveJob) -> dict[str, Any]:
    """The save preview, condensed for the page: per category, what goes in."""
    summary = operations.save_summary(job)
    categories = []
    for category_id, content in summary["categories"].items():
        files = sum(info["files"] for info in content["data"].values())
        size = sum(info["size"] for info in content["data"].values())
        categories.append(
            {
                "id": category_id,
                "configFiles": list(content["config"]),
                "files": files,
                "size": _size(size),
            }
        )
    bundled = [s["name"] for s in summary["store"] if s["bundled"]]
    return {
        "categories": categories,
        "defaults": summary["defaults"],
        "favourites": summary["favourites"] or 0,
        "store": len(summary["store"]),
        "storeBundled": bundled,
        "storeNotBundled": [
            {"name": name, "reason": reason}
            for name, reason in summary["store_not_bundled"].items()
        ],
    }


def _plan_view(
    plan: planning.Plan, source: archive.Archive, detected: str | None, path: Path
) -> dict[str, Any]:
    """The plan for the page: the JSON report plus a few totals."""
    report = operations.plan_report(plan, source, detected)
    titles = {c.id: c.title for c in operations.load_manifest().categories}
    categories: dict[str, dict[str, Any]] = {}
    for config in report["config"]:
        entry = categories.setdefault(
            config["category"], {"title": titles.get(config["category"], config["category"])}
        )
        entry.setdefault("lines", []).append(
            f"{config['file']}: {_count(len(config['changes']), 'change')}, "
            f"{config['unchanged']} unchanged"
        )
    for data in report["data"]:
        entry = categories.setdefault(
            data["category"], {"title": titles.get(data["category"], data["category"])}
        )
        entry.setdefault("lines", []).append(
            f"{data['path']}: {data['new']} new, {_count(data['changed'], 'changed file')}"
        )
    if report["favourites"] is not None:
        favourites = next(c for c in operations.load_manifest().categories if c.favourites)
        categories.setdefault(favourites.id, {"title": favourites.title})
    for category in categories.values():
        category.setdefault("lines", [])
    report["file"] = path.name
    report["path"] = str(path)
    report["categoryList"] = [{"id": k, **v} for k, v in categories.items()]
    report["empty"] = plan.is_empty()
    return report
