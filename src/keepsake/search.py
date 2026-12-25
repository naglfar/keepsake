"""Settings of the search (KRunner), the clipboard and the session: names to show, and the one
that Plasma 6 has under another name without taking the old one over."""

import re
from dataclasses import replace

from keepsake.archive import ConfigMember
from keepsake.i18n import i18n, i18nc
from keepsake.kconfig import KConfigFile
from keepsake.manifest import Manifest
from keepsake.named_files import Shown

SEARCH, CLIPBOARD, SESSION = "krunnerrc", "klipperrc", "ksmserverrc"
COMMANDS = ("Commandline",)
"""Keys of the clipboard's actions that hold a command."""
GENERAL = ("General",)
OLD_HISTORY, HISTORY = "HistoryEnabled", "historyBehavior"
ACTION = re.compile(r"Action_(\d+)(?:/Command_(\d+))?")
"""The groups of the clipboard's actions, counted from 0."""


def modernized(
    members: list[ConfigMember], saved_major: int | None, manifest: Manifest
) -> list[ConfigMember]:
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


def shown(file: str, group: tuple[str, ...], key: str, value: str | None = None) -> Shown:
    """Which action of the clipboard a setting is for, and what a value means."""
    if file == CLIPBOARD and group and (match := ACTION.fullmatch(group[0])):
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
    text = None
    if (file, key) == (SEARCH, HISTORY):
        text = {
            "Disabled": i18nc("the search history is", "off"),
            "CompletionSuggestion": i18nc("the search history", "suggests searches"),
            "ImmediateCompletion": i18nc("the search history", "completes searches"),
        }.get(value or "")
    elif (file, key) == (SESSION, "loginMode"):
        text = {
            "restorePreviousLogout": i18nc("applications opened at login", "from the last logout"),
            "restoreSavedSession": i18nc("applications opened at login", "from a saved session"),
            "emptySession": i18nc("applications opened at login", "none"),
        }.get(value or "")
    return Shown(None, None, text)


def place() -> str:
    """Where a command is used, in the list of what does not work here."""
    return i18n("clipboard")
