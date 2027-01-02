"""Names of settings as System Settings shows them on this system.

Config keys like ``CommandWindow1`` mean little to a user. The modules of System Settings
(KCMs) bind each control to its setting, with its label and, for a choice, the names of
the values::

    QQC2.ComboBox {
        Kirigami.FormData.label: i18nd("kcmkwm", "&Left click:")
        model: [{text: i18nd("kcmkwm", "Focus and raise"), value: X.CommandWindow1_ActivateRaise}]
        KCM.SettingStateBinding { configObject: …; settingName: "CommandWindow1" }
    }

The QML comes from the modules installed on the current platform (see kcm_sources.py),
and the texts are translated with this system's gettext catalogs, into the language
the user's session uses. Common settings that no module ties to their key are named by a
table (known/setting_names.toml).
"""

import gettext
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path

from keepsake.i18n import i18n, i18nc, languages, mark
from keepsake.kcm_sources import Module
from keepsake.known import setting_names
from keepsake.kwin_addons import Addon
from keepsake.settings_forms import Words

LOCALE_DIRS = ("/usr/share/locale", "/usr/local/share/locale")
# Modules that repeat settings of others under labels of their own (Quick Settings).
REPEATING = {"kcm_landingpage"}

# Title bar buttons, as KWin stores them (kwinrc [org.kde.kdecoration2] ButtonsOnLeft),
# with their names in the decoration module (kwin/src/kcms/decoration, buttonsmodel.cpp).
DECORATION = "kcm_kwindecoration"
SEARCH = "kcm_plasmasearch"
FAVORITES = "Plugins][Favorites"
TITLE_BAR_BUTTONS = {
    "M": "Window menu",
    "N": "Application menu",
    "S": "On all desktops",
    "H": "Context help",
    "I": "Minimize",
    "A": "Maximize",
    "X": "Close",
    "F": "Keep above other windows",
    "B": "Keep below other windows",
    "E": "Hide from screenshots and screen recordings",
    "L": "Shade",
    "_": "Spacer",
}
TITLE_BAR_KEYS = {
    "buttonsonleft": mark("Title bar buttons on the left"),
    "buttonsonright": mark("Title bar buttons on the right"),
}


@dataclass(frozen=True)
class Text:
    """A translatable string from QML: i18n(), i18nc(), i18nd(), i18ndc()."""

    msgid: str
    context: str | None = None
    domain: str | None = None


@dataclass
class Binding:
    setting: str
    label: list[Text] = field(default_factory=list)
    """Parts of the label, joined with a space (a form label and a checkbox text)."""
    section: Text | None = None
    choices: dict[str, Text] = field(default_factory=dict)
    """Choice name (the enum value after its prefix) → its text."""
    joined: bool = False
    """The label is a form label and a checkbox text: "Bounce keys: Enable"."""
    page: bool = False
    """Bound by the page itself (a theme picker): the module's name is its label."""


@dataclass
class Label:
    text: str
    module: str
    """The System Settings page, e.g. "Window Actions"."""
    section: str
    values: dict[str, str] = field(default_factory=dict)
    """Normalized choice (see _words) → its text."""
    decode: "Callable[[str], str] | None" = None
    """For values made of parts, such as title bar buttons."""

    def value(self, value: str | None) -> str | None:
        if value is None:
            return None
        if self.decode is not None:
            return self.decode(value)
        return self.values.get(_words(value))

    @property
    def where(self) -> str:
        return " › ".join(p for p in (self.module, self.section) if p)  # noqa: RUF001


# -- QML ---------------------------------------------------------------------------------


@dataclass
class _Node:
    type: str
    start: int
    end: int = -1
    parent: "_Node | None" = None
    children: list["_Node"] = field(default_factory=list)
    own: str | None = field(default=None, repr=False, compare=False)
    """Its text with brackets blanked out, see ``_own_text``; worked out once."""


_TYPE_BEFORE_BRACE = re.compile(r"([A-Z][\w]*(?:\.[A-Z]?[\w]*)*)\s*$")
_TOKEN = re.compile(r"[\"'`{}]|//|/\*")
"""What ``_tree`` looks at: everything else is passed over in one go."""
_BRACKETS = re.compile(r"[()\[\]{}]")


def _skip_string(text: str, i: int) -> int:
    quote = text[i]
    i += 1
    while i < len(text) and text[i] != quote:
        i += 2 if text[i] == "\\" else 1
    return i + 1


def _tree(text: str) -> tuple[_Node, str]:
    """QML object declarations (``Type {`` … ``}``) as a tree, and the text with strings
    and comments blanked out, so that braces and colons in them do not count.

    It jumps from one quote, comment or brace to the next: going through the KCMs' 1.7 MB
    of QML a character at a time took most of a second."""
    root = _Node("", 0, len(text))
    plain: list[str] = []  # the blanked text, in pieces; text[done:] is still to add
    done = 0
    stack: list[_Node | None] = [root]  # None: a JavaScript block or object literal

    def blank(start: int, end: int) -> None:
        nonlocal done
        plain.append(text[done:start])
        plain.append(" " * (end - start))
        done = end

    def before(i: int, size: int = 120) -> str:
        """The last ``size`` characters of the blanked text before ``i``."""
        parts, length = [text[done:i]], i - done
        for piece in reversed(plain):
            if length >= size:
                break
            parts.append(piece)
            length += len(piece)
        return "".join(reversed(parts))[-size:]

    i = 0
    while (found := _TOKEN.search(text, i)) is not None:
        i, token = found.start(), found.group()
        if token in "\"'`":
            end = _skip_string(text, i)
            blank(i + 1, max(i + 1, min(end - 1, len(text))))  # the quotes stay
            i = end
        elif token == "//":
            end = text.find("\n", i)
            i = len(text) if end < 0 else end
            blank(found.start(), i)
        elif token == "/*":
            end = text.find("*/", i + 2)
            i = len(text) if end < 0 else end + 2
            blank(found.start(), i)
        elif token == "{":
            match = _TYPE_BEFORE_BRACE.search(before(i))
            parent = next(n for n in reversed(stack) if n is not None)
            if match and stack[-1] is not None:
                node = _Node(match.group(1), i, parent=parent)
                parent.children.append(node)
                stack.append(node)
            else:
                stack.append(None)
            i += 1
        else:  # "}"
            if len(stack) > 1:
                node = stack.pop()
                if node is not None:
                    node.end = i
            i += 1
    plain.append(text[done:])
    return root, "".join(plain)


def _own_text(node: _Node, plain: str) -> str:
    """The node's text with everything inside brackets blanked: what is left is set on
    the node itself, not in a child object or in a nested block or list."""
    if node.own is None:
        begin, end = node.start + 1, node.end if node.end >= 0 else len(plain)
        pieces, done, depth = [], begin, 0
        for found in _BRACKETS.finditer(plain, begin, end):
            i = found.start()
            pieces.append(" " * (i - done) if depth > 0 else plain[done:i])
            if plain[i] in "([{":
                depth += 1
                pieces.append(" " if depth > 0 else plain[i])
            else:
                pieces.append(" " if depth > 0 else plain[i])
                depth -= 1
            done = i + 1
        pieces.append(" " * (end - done) if depth > 0 else plain[done:end])
        node.own = "".join(pieces)
    return node.own


def _property(node: _Node, plain: str, text: str, name: str) -> str | None:
    """The raw value of a property set on this node itself, not in a child object or in a
    nested block or list (up to the end of its line, or its balanced brackets)."""
    # Up to the colon only: what follows is blanked when it opens a list or block.
    match = re.search(rf"(?m)(?:^|[;\s]){re.escape(name)}\s*:", _own_text(node, plain))
    if match is None:
        return None
    offset = node.start + 1 + match.end()
    while offset < len(plain) and plain[offset] in " \t":
        offset += 1
    return text[offset : _value_end(plain, offset)].strip()


def _value_end(plain: str, i: int) -> int:
    depth = 0
    while i < len(plain):
        char = plain[i]
        if char in "([{":
            depth += 1
        elif char in ")]}":
            if depth == 0:
                return i
            depth -= 1
        elif char in "\n;" and depth == 0:
            return i
        i += 1
    return i


_I18N = re.compile(r"\bi18n(d?)(c?)\s*\(")


def _string(text: str, i: int) -> tuple[str | None, int]:
    while i < len(text) and text[i] in " \t\n,":
        i += 1
    if i >= len(text) or text[i] not in "\"'":
        return None, i
    end = _skip_string(text, i)
    raw = text[i + 1 : end - 1]
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m[1], m[1]), raw), end


def _text(expression: str | None) -> Text | None:
    """The first i18n call in an expression."""
    if not expression:
        return None
    match = _I18N.search(expression)
    if match is None:
        return None
    position = match.end()
    domain = context = None
    if match.group(1):
        domain, position = _string(expression, position)
    if match.group(2):
        context, position = _string(expression, position)
    msgid, _ = _string(expression, position)
    if msgid is None:
        return None
    return Text(msgid, context, domain)


def _choices(control: _Node, plain: str, text: str) -> dict[str, Text]:
    """A combo box's choices: enum value name → its text, from an inline model or a list
    property of the file (``model: root.commandAllModel``)."""
    model = _property(control, plain, text, "model")
    if not model:
        return {}
    role = _string(_property(control, plain, text, "textRole") or "", 0)[0] or "text"
    reference = re.fullmatch(r"(?:\w+\.)?(\w+)", model)
    if reference:
        found = re.search(rf"\b{reference.group(1)}\s*:\s*\[", plain)
        if found is None:
            return {}
        start = found.end() - 1
        model = text[start : _value_end(plain, start) + 1]
    choices = {}
    for entry in re.finditer(r"\{([^{}]*)\}", model):
        body = entry.group(1)
        # An enum's name (``S.CommandWindow1_Activate``, ``Private.KCM.TextOnly``) or a text.
        value = re.search(r"""\bvalue["']?\s*:\s*(?:(?:\w+\.)+(\w+)|"([^"]*)")""", body)
        own = re.search(
            rf"""\b{re.escape(role)}["']?\s*:\s*(i18n\w*\s*\((?:[^()]|\([^()]*\))*\))""", body
        )
        label = _text(own.group(1)) if own else None
        if value and label:
            name, quoted = value.groups()
            choices[name.split("_", 1)[-1] if name else quoted] = label
    return choices


def _radio_value(setting: str, control: _Node, plain: str, text: str) -> str | None:
    """The value a radio button sets: from ``onToggled: … .setting = false``, or from
    ``checked: !….setting`` / ``checked: ….setting === 2``."""
    name = rf"\.(?i:{re.escape(setting[0])}){re.escape(setting[1:])}\b"
    toggled = _property(control, plain, text, "onToggled") or ""
    assigned = re.search(rf"{name}\s*=\s*(true|false|-?\d+(?:\.\d+)?|\"[^\"]*\")", toggled)
    if assigned:
        return assigned.group(1).strip('"')
    checked = _property(control, plain, text, "checked") or ""
    compared = re.search(rf"{name}\s*===?\s*(-?\d+(?:\.\d+)?|\"[^\"]*\"|true|false)", checked)
    if compared:
        return compared.group(1).strip('"')
    if re.search(rf"!\s*[\w.]*{name}", checked):
        return "false"
    if re.search(name, checked):
        return "true"
    return None


def parse(text: str) -> list[Binding]:
    """The settings a KCM's QML file binds, with their labels."""
    root, plain = _tree(text)
    found = []

    def label_of(node: _Node) -> Text | None:
        for name in ("Kirigami.FormData.label", "FormData.label"):
            value = _text(_property(node, plain, text, name))
            if value:
                return value
        if node.type.endswith("FormEntry"):
            return _text(_property(node, plain, text, "title"))
        return None

    def walk(node: _Node) -> None:
        for child in node.children:
            if child.type.endswith("SettingStateBinding"):
                name = re.search(r'settingName\s*:\s*"(\w+)"', text[child.start : child.end])
                if name:
                    found.append(_binding(name.group(1), node))
            walk(child)

    def _binding(setting: str, control: _Node) -> Binding:
        binding = Binding(setting)
        own = label_of(control)
        caption = _text(_property(control, plain, text, "text"))
        outer, section = None, None
        ancestor = control.parent
        while ancestor is not None:
            if outer is None:
                outer = label_of(ancestor)
            if section is None and ancestor.type.endswith("FormGroup"):
                section = _text(_property(ancestor, plain, text, "title"))
            ancestor = ancestor.parent
        if own:
            binding.label = [own]
        elif control.type.endswith("RadioButton"):
            # A radio button's text names a value; without a label for its group, another
            # button of the group carries it.
            binding.label = [outer] if outer else []
        else:
            binding.label = [t for t in (outer, caption) if t]
            binding.joined = bool(outer and caption)
        binding.section = section
        binding.page = control.parent is root
        binding.choices = _choices(control, plain, text)
        if control.type.endswith("RadioButton") and caption:
            value = _radio_value(setting, control, plain, text)
            if value is not None:
                binding.choices[value] = caption
        return binding

    walk(root)
    return found


# -- lookup ------------------------------------------------------------------------------


def _words(value: str) -> str:
    """A choice name or value as a comparable key: ``ActivateRaiseOnReleaseAndPassClick``
    and ``Activate, pass click and raise on release`` both become the same words."""
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", value)
    words = [w for w in re.findall(r"[a-z0-9]+", spaced.lower()) if w not in _FILLER]
    return " ".join(sorted(words))


_FILLER = {"and", "on", "the", "a", "an", "to", "of"}


def _clean(text: str) -> str:
    text = re.sub(r"&(.)", r"\1", text).replace("&&", "&")
    return text.strip().rstrip(":").strip()


class Translator:
    """gettext over this system's catalogs, in the session's language."""

    def __init__(self, locale_dirs: list[Path] | None = None) -> None:
        self.dirs = locale_dirs if locale_dirs is not None else _locale_dirs()
        self.languages = languages()
        self._catalogs: dict[str, gettext.NullTranslations | None] = {}

    def _catalog(self, domain: str) -> gettext.NullTranslations | None:
        if domain not in self._catalogs:
            found = None
            for folder in self.dirs:
                try:
                    found = gettext.translation(domain, str(folder), self.languages)
                    break
                except OSError:
                    continue
            self._catalogs[domain] = found
        return self._catalogs[domain]

    def __call__(self, text: Text, domains: list[str]) -> str:
        for domain in ([text.domain] if text.domain else []) + domains:
            catalog = self._catalog(domain)
            if catalog is None:
                continue
            translated = (
                catalog.pgettext(text.context, text.msgid)
                if text.context
                else catalog.gettext(text.msgid)
            )
            if translated != text.msgid:
                return _clean(translated)
        return _clean(text.msgid)


def _locale_dirs() -> list[Path]:
    folders = [Path(d) / "locale" for d in os.environ.get("XDG_DATA_DIRS", "").split(":") if d]
    folders += [Path(d) for d in LOCALE_DIRS]
    seen, result = set(), []
    for folder in folders:
        if folder.is_dir() and folder not in seen:
            seen.add(folder)
            result.append(folder)
    return result


def _domains(module: str) -> list[str]:
    """Likely translation domains of a KCM whose QML uses i18n() without one."""
    stem = module.removeprefix("kcm_")
    return [module, f"kcm{stem}", f"kcm_{stem}", stem]


def _addon_of(group: str) -> str:
    """The id of the effect or script with this group of settings in kwinrc, or ""."""
    kind, _, rest = group.partition("-")
    return rest.split("][")[0] if kind in ("Effect", "Script") else ""


class Labels:
    """Setting name → label, from the QML and metadata of this system's KCMs."""

    def __init__(
        self,
        modules: dict[str, Module],
        translate: Translator | None = None,
        addons: dict[str, Addon] | None = None,
        search_plugins: dict[str, dict[str, str]] | None = None,
    ) -> None:
        """``modules``: as ``kcm_sources.read()`` finds them; ``addons``: KWin's effects and
        scripts, as ``kwin_addons.read()`` does; ``search_plugins``: KRunner's, as
        ``search_plugins.read()`` does."""
        translate = translate or Translator()
        names = {name: module.name(translate.languages) for name, module in modules.items()}
        found: dict[str, Label | None] = {}
        values: dict[str, dict[str, str]] = {}  # also from controls without a label
        for module, source in ((m, qml) for m in sorted(modules) for qml in modules[m].qml):
            if module in REPEATING:
                continue
            domains = _domains(module)
            for binding in parse(source):
                values.setdefault(binding.setting.lower(), {}).update(
                    {_words(c): translate(t, domains) for c, t in binding.choices.items()}
                )
                shown = (": " if binding.joined else " ").join(
                    translate(t, domains) for t in binding.label
                )
                if not shown and binding.page:
                    shown = names.get(module, "")
                if not shown:
                    continue
                label = Label(
                    shown,
                    names.get(module, ""),
                    translate(binding.section, domains) if binding.section else "",
                    {_words(c): translate(t, domains) for c, t in binding.choices.items()},
                )
                key = binding.setting.lower()
                previous = found.get(key, label)
                if previous is None or previous.text != label.text:
                    found[key] = None  # the same name with two labels: do not guess
                elif previous is not label:
                    previous.values.update(label.values)
                else:
                    found[key] = label
        self._labels = {k: v for k, v in found.items() if v is not None}
        for key, label in self._labels.items():
            label.values = {**values.get(key, {}), **label.values}
        self._title_bar(names.get(DECORATION, ""), translate)
        self._pages, self._translate = names, translate
        self._addons = {
            id_: Label(addon.names.name(translate.languages), names.get(addon.page, ""), "")
            for id_, addon in (addons or {}).items()
        }
        self._addon_settings = {
            id_: self._of_addon(addon, self._addons[id_]) for id_, addon in (addons or {}).items()
        }
        self._search = {
            id_: Module(names=plugin).name(translate.languages)
            for id_, plugin in (search_plugins or {}).items()
        }

    def _of_addon(self, addon: Addon, shown: Label) -> dict[str, Label]:
        """The settings of an effect or script, as its dialog calls them."""
        translate = self._translate
        if addon.locale:
            translate = Translator([*translate.dirs, addon.locale])

        def say(words: Words) -> str:
            return translate(Text(*words, addon.catalog or None), [])

        names = {key: ": ".join(map(say, c.label)) for key, c in addon.settings.items()}
        found = {}
        for key, control in addon.settings.items():
            name = names[key]
            if control.box and list(names.values()).count(name) > 1:  # for opening, for closing
                name = f"{say(control.box)}: {name}"
            values = {_words(value): say(text) for value, text in control.values.items()}
            found[key] = Label(name, shown.module, shown.text, values)
        return found

    def _title_bar(self, module: str, translate: "Translator") -> None:
        names = {c: translate(Text(n, None, DECORATION), []) for c, n in TITLE_BAR_BUTTONS.items()}

        def decode(value: str) -> str:
            return ", ".join(names.get(c, c) for c in value) or i18nc(
                "no title bar buttons", "none"
            )

        for key, text in TITLE_BAR_KEYS.items():
            label = self._labels.get(key) or Label(
                i18n(text), module, translate(Text("Titlebar", None, DECORATION), [])
            )
            label.decode = decode
            self._labels[key] = label

    def __len__(self) -> int:
        return len(self._labels)

    def get(self, key: str, file: str = "", group: str = "") -> Label | None:
        """``file`` and ``group`` find the settings in the table. Modules only tell the key,
        and one like ``Timeout`` is in several files: the table goes first if it has another
        page, or a text of Keepsake's own, which it has where KDE's cannot stand alone."""
        if file == "kwinrc" and (id_ := _addon_of(group)):
            own = self._addon_settings.get(id_, {}).get(key)
            if own:
                return own
        found = self._labels.get(key.lower())
        name = setting_names.find(file, group, key)
        listed = self._from_table(name) if name else None
        if name and listed and (found is None or found.module != listed.module):
            found = listed
        elif name and listed and found and name.text and not name.catalog:
            found = replace(listed, values=found.values, decode=found.decode)
        if found is None and (file, group) == ("kwinrc", "Plugins") and key.endswith("Enabled"):
            return self._addons.get(key.removesuffix("Enabled"))
        if file == "krunnerrc" and group.startswith("Plugins"):
            return self._search_label(group, key)
        if found and name and name.values:
            own = {_words(value): text for value, text in name.own_values().items()}
            found = replace(found, values={**found.values, **own})
        return found

    def listed(self, key: str, file: str, group: str) -> Label | None:
        """Only what the table says of this very setting."""
        name = setting_names.find(file, group, key)
        found = self._from_table(name) if name else None
        if name and found and name.values:
            own = {_words(value): text for value, text in name.own_values().items()}
            found = replace(found, values=own)
        return found

    def _search_label(self, group: str, key: str) -> Label | None:
        """Of a search plugin's switch, or the list of those whose results come first."""
        page = self._pages.get(SEARCH, "")
        if (group, key) == (FAVORITES, "plugins"):
            return Label(i18n("Favorites, in this order"), page, "", decode=self._search_names)
        name = self._search.get(key.removesuffix("Enabled"))
        return Label(name, page, "") if name and key.endswith("Enabled") else None

    def _search_names(self, value: str) -> str:
        ids = [part.strip() for part in value.split(",") if part.strip()]
        return ", ".join(self._search.get(id_, id_) for id_ in ids)

    def group(self, file: str, group: str) -> str | None:
        """The name of the effect, script or search plugin whose settings are in this group."""
        if file == "krunnerrc" and group.startswith("Runners]["):
            return self._search.get(group.split("][")[1])
        if file.startswith("krunnerplugins/"):  # named by the plugin's id
            return self._search.get(file.removeprefix("krunnerplugins/").removesuffix("rc"))
        found = self._addons.get(_addon_of(group)) if file == "kwinrc" else None
        return found.text if found else None

    def _from_table(self, name: setting_names.Name) -> Label | None:
        page = self._pages.get(name.module, "")
        if name.text is None:
            return Label(page, "", "") if page else None
        text = Text(name.text, name.context, name.catalog)
        section = Text(name.section, None, name.page_catalog) if name.section else None
        return Label(
            self._translated(text) if name.catalog else name.own(),
            page,
            self._translate(section, []) if section else "",
        )

    def _translated(self, text: Text) -> str:
        """Without its context too, as older versions of Plasma often gave none."""
        plain = _clean(text.msgid)
        shown = self._translate(text, [])
        if shown == plain and text.context:
            shown = self._translate(Text(text.msgid, None, text.domain), [])
        return shown
