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


Groups = dict[str, tuple[str, list[tuple[str, str]]]]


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
        profile = KConfigFile.read_or_empty(folder / "profile")
        _set_groups(
            groups(profile) or _first_groups(home), here, _text(profile, ("GroupOrder",), "0")
        )
    if "config" in names:
        session.call(*CONTROLLER, "ReloadConfig", "")
    for name in sorted(names):
        if name.startswith("conf/"):
            session.call(*CONTROLLER, "ReloadAddonConfig", "s", Path(name).stem)
    return True


def _set_groups(wanted: Groups, here: list[str], current: str) -> None:
    if not wanted:
        return
    current = current if current in wanted else next(iter(wanted))
    for name, group in wanted.items():
        if name not in here:
            session.call(*CONTROLLER, "AddInputMethodGroup", "s", name)
        _set_group(name, *group)
    session.call(*CONTROLLER, "SwitchInputMethodGroup", "s", current)
    for name in here:
        if name not in wanted:
            session.call(*CONTROLLER, "RemoveInputMethodGroup", "s", name)
    # Only this writes ``profile`` at once: not the order, nor that a group is gone.
    _set_group(current, *wanted[current])


def _set_group(name: str, layout: str, methods: list[tuple[str, str]]) -> None:
    items = [text for method in methods for text in method]
    info = (name, layout, str(len(methods)), *items)
    session.call(*CONTROLLER, "SetInputMethodGroupInfo", "ssa(ss)", *info)


def _first_groups(home: Path) -> Groups:
    """What Fcitx begins with if it has no profile: the keyboard layouts. Its own way to go back to
    them (``ResetIMList``) crashes 5.1.25 with more than one layout, as it looks for a group that
    it has just deleted."""
    known = session.query(*CONTROLLER, "AvailableInputMethods")
    if not isinstance(known, list):
        return {}
    names = {method[0] for method in known if method}
    settings = KConfigFile.read_or_empty(home / ".config/kxkbrc")
    layouts, variants = (
        (settings.get(("Layout",), key) or "").split(",") for key in ("LayoutList", "VariantList")
    )
    found = []
    for number, layout in enumerate(layouts):
        variant = variants[number] if number < len(variants) else ""
        for name in (f"{layout}-{variant}", layout):
            if f"keyboard-{name}" in names:
                found.append(name)
                break
    found = list(dict.fromkeys(found)) or ["us"]
    return {"Default": (found[0], [(f"keyboard-{name}", "") for name in found])}


def groups(profile: KConfigFile) -> Groups:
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
