"""Settings of the search (KRunner), the clipboard and the session: names to show, and what
Plasma 6 has under another name or in another place without taking the old one over."""

import re
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

from keepsake.i18n import i18n, i18nc
from keepsake.kconfig import KConfigFile
from keepsake.manifest import Manifest
from keepsake.named_files import NamedFiles, Shown, files_in

if TYPE_CHECKING:
    from keepsake.archive import ConfigMember, DataMember

SEARCH = "krunnerrc"
KEYWORDS = "kuriikwsfilterrc"
"""The web search keywords. What each stands for is in a desktop file of one of these folders."""
OLD_ENGINES, ENGINES = "kservices5/searchproviders", "kf6/searchproviders"
ACTIONS = "plasmashellrc"
"""Where the clipboard, which runs in the Plasma shell, keeps its actions."""
COMMANDS = ("Commandline",)
"""Keys of the clipboard's actions that hold a command."""
GENERAL = ("General",)
OLD_HISTORY, HISTORY = "HistoryEnabled", "historyBehavior"
ACTION = re.compile(r"Action_(\d+)(?:/Command_(\d+))?")
"""The groups of the clipboard's actions, counted from 0."""


def modernized(
    members: list["ConfigMember"], saved_major: int | None, manifest: Manifest
) -> list["ConfigMember"]:
    """The settings of a backup as the Plasma of ``manifest`` keeps them: Plasma 5 can only
    switch the search history on or off, which Plasma 6 does not look at. Without this, a
    history the user has switched off would be on again."""
    if saved_major != 5 or manifest.plasma == 5:
        return members
    return [
        replace(m, document=_with_history(m.document)) if m.file == SEARCH else m for m in members
    ]


def _with_history(old: KConfigFile) -> KConfigFile:
    document = KConfigFile.parse(old.dump())
    if (document.get(GENERAL, OLD_HISTORY) or "").strip().lower() == "false":
        document.set(GENERAL, HISTORY, "Disabled")
    document.remove(GENERAL, OLD_HISTORY)
    return document


def moved(members: Sequence["DataMember"], manifest: Manifest) -> list["DataMember"]:
    """The files of a backup where the Plasma of ``manifest`` looks for them: the user's web
    search keywords of Plasma 5 are in another folder, but are the same files."""
    if manifest.plasma == 5:
        return list(members)
    return [
        replace(m, path=ENGINES + m.path.removeprefix(OLD_ENGINES))
        if m.path.startswith(OLD_ENGINES + "/")
        else m
        for m in members
    ]


class KeywordNames:
    """What the web search keywords are called, such as Wikipedia."""

    def __init__(self, data_dirs: list[Path]) -> None:
        self._files = NamedFiles(
            files_in(OLD_ENGINES, "*.desktop", data_dirs)
            | files_in(ENGINES, "*.desktop", data_dirs)
        )

    def shown(self, key: str, value: str | None) -> Shown:
        if value is None:
            return Shown()
        if key == "KeywordDelimiter":
            return Shown(
                value={
                    ":": i18nc("between a web search keyword and the search", "colon"),
                    " ": i18nc("between a web search keyword and the search", "space"),
                }.get(value)
            )
        if key in ("DefaultWebShortcut", "PreferredWebShortcuts"):
            names = [self._files.name(f"{id_}.desktop", "Desktop Entry") or id_
                     for id_ in value.split(",") if id_]  # fmt: skip
            return Shown(value=", ".join(names) or i18nc("no web search keyword", "none"))
        return Shown()


def shown(group: tuple[str, ...], key: str, value: str | None = None) -> Shown:
    """Which action of the clipboard a setting is for, and what its values mean."""
    if group and (match := ACTION.fullmatch(group[0])):
        action, command = int(match[1]) + 1, match[2]
        if command is None:
            return Shown(i18n("Clipboard action {number}", number=action))
        return Shown(
            i18n(
                "Clipboard action {number}, command {command}",
                number=action,
                command=int(command) + 1,
            ),
            None,
            {
                "0": i18nc("the output of a clipboard action", "is ignored"),
                "1": i18nc("the output of a clipboard action", "replaces the text"),
                "2": i18nc("the output of a clipboard action", "is added to the history"),
            }.get(value or "")
            if key == "Output"
            else None,
        )
    return Shown()


def place() -> str:
    """Where a command is used, in the list of what does not work here."""
    return i18n("clipboard")
