"""Fcitx 5, for those who write with an input method. While it runs it has its input methods in
memory and writes them to ``profile`` when it ends, over what a restore has written. So it is told
of them, in the way its settings do it."""

from collections.abc import Iterable
from pathlib import Path

from keepsake import session
from keepsake.kconfig import KConfigFile
from keepsake.paths import inside

FOLDER = "~/.config/fcitx5"
CONTROLLER = ("org.fcitx.Fcitx5", "/controller", "org.fcitx.Fcitx.Controller1")


def update(home: Path, changed: Iterable[str | Path]) -> bool:
    """Have a running Fcitx take over the files in ``changed``; it is not started for it."""
    folder = home / FOLDER[2:]
    names = {str(Path(p).relative_to(folder)) for p in changed if inside(p, folder)}
    if any(inside(folder, p) for p in changed):  # an undo that takes away the whole folder
        names |= {"profile", "config"}
    here = session.query(*CONTROLLER, "InputMethodGroups") if names else None
    if here is None:
        return False
    if "profile" in names:
        if (folder / "profile").exists():
            _set_groups(KConfigFile.read_or_empty(folder / "profile"), here)
        else:  # as Fcitx begins without one
            session.call(*CONTROLLER, "ResetIMList", "")
    if "config" in names:
        session.call(*CONTROLLER, "ReloadConfig", "")
    for name in sorted(names):
        if name.startswith("conf/"):
            session.call(*CONTROLLER, "ReloadAddonConfig", "s", Path(name).stem)
    return True


def _set_groups(profile: KConfigFile, here: list[str]) -> None:
    wanted = groups(profile)
    if not wanted:
        return
    for name, (layout, methods) in wanted.items():
        if name not in here:
            session.call(*CONTROLLER, "AddInputMethodGroup", "s", name)
        items = [text for method in methods for text in method]
        info = (name, layout, str(len(methods)), *items)
        session.call(*CONTROLLER, "SetInputMethodGroupInfo", "ssa(ss)", *info)
    order = _text(profile, ("GroupOrder",), "0")
    session.call(
        *CONTROLLER, "SwitchInputMethodGroup", "s", order if order in wanted else next(iter(wanted))
    )
    for name in here:
        if name not in wanted:
            session.call(*CONTROLLER, "RemoveInputMethodGroup", "s", name)


def groups(profile: KConfigFile) -> dict[str, tuple[str, list[tuple[str, str]]]]:
    """Name → keyboard layout, and each input method with a layout of its own or an empty one."""
    found = {}
    there = set(profile.groups())
    number = 0
    while (group := (f"Groups/{number}",)) in there:
        methods = []
        item = 0
        while (inner := (f"Groups/{number}/Items/{item}",)) in there:
            methods.append((_text(profile, inner, "Name"), _text(profile, inner, "Layout")))
            item += 1
        name, layout = _text(profile, group, "Name"), _text(profile, group, "Default Layout")
        if name and layout and methods:
            found[name] = (layout, methods)
        number += 1
    return found


def _text(profile: KConfigFile, group: tuple[str, ...], key: str) -> str:
    """A value, without the quotes Fcitx puts around some."""
    value = profile.get(group, key) or ""
    if len(value) > 1 and value[0] == value[-1] == '"':
        value = value[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return value
