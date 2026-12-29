"""A stand-in for KDE's shortcut service (kglobalacceld), as far as Keepsake meets it: it
reads the file once, keeps all shortcuts in memory, and with each change writes them all."""

from pathlib import Path

from keepsake import commands, session, shortcuts
from keepsake.kconfig import KConfigFile
from keepsake.origin import key_names

Codes = frozenset[tuple[int, ...]]


class ShortcutService:
    def __init__(self, monkeypatch, config_home: Path, defaults: dict[tuple[str, str], str]):
        """``defaults``: what the running applications have registered, with the keys as in
        the file (tabs between them)."""
        self.config_home = config_home
        self.defaults = {action: self.codes(keys) for action, keys in defaults.items()}
        self.names: dict[int, str] = {}
        for keys in defaults.values():
            self.learn(keys)
        self.calls: list[tuple[str, str]] = []
        """The actions whose keys were set, in order."""
        self.log_in()
        monkeypatch.setattr(session, "query", self.query)
        monkeypatch.setattr(session, "call", self.call)
        monkeypatch.setattr(session, "plasmashell", lambda: "systemd")
        monkeypatch.setattr(session, "stop_plasmashell", lambda _how: True)
        monkeypatch.setattr(session, "start_plasmashell", lambda _how: self.write() or True)

    @staticmethod
    def codes(keys: str) -> Codes:
        found = shortcuts._codes(key_names(keys))
        assert found is not None, keys
        return found

    def learn(self, keys: str) -> None:
        for name in key_names(keys):
            for sequence in shortcuts._codes([name]) or ():
                self.names[sequence[0]] = name

    def log_in(self) -> None:
        """Read the file, as at the start of a session."""
        self.keys = dict(self.defaults)
        for action, names in shortcuts._in_file(shortcuts.read(self.config_home)).items():
            self.learn("\t".join(names))
            if action in self.keys:
                self.keys[action] = self.codes("\t".join(names))

    def write(self) -> None:
        document = shortcuts.read(self.config_home)
        for names in shortcuts._in_file(document).values():
            self.learn("\t".join(names))  # only to write codes as text again
        for component, name in shortcuts._in_file(document):
            if (component, name) not in self.keys and not component.endswith(".desktop"):
                document.remove((component,), name)  # it writes only what it knows
        for (component, name), keys in self.keys.items():
            default = self.defaults[component, name]
            if component.endswith(".desktop"):
                group = ("services", component)
                if keys == default:
                    document.remove(group, name)
                else:
                    document.set(group, name, self.text(keys))
            else:
                document.set((component,), name, f"{self.text(keys)},{self.text(default)},{name}")
        (self.config_home / "kglobalshortcutsrc").write_bytes(document.dump())

    def text(self, keys: Codes) -> str:
        return "\t".join(self.names.get(k[0], hex(k[0])) for k in sorted(keys)) or "none"

    def now(self, component: str, name: str) -> str:
        return self.text(self.keys[component, name])

    def file(self) -> KConfigFile:
        return shortcuts.read(self.config_home)

    # -- on the bus -----------------------------------------------------------------------

    def query(self, service: str, path: str, _interface: str, method: str, *_args: str):
        assert service == "org.kde.kglobalaccel"
        components = sorted({component for component, _ in self.keys})
        if method == "allComponents":
            return [f"/component/{index}" for index in range(len(components))]
        component = components[int(path.rpartition("/")[2])]
        assert method == "allShortcutInfos"
        return [
            [name, name, component, component, "default", "Default", self.numbers(keys),
             self.numbers(self.defaults[of, name])]
            for (of, name), keys in self.keys.items()
            if of == component
        ]  # fmt: skip

    def new_commands(self) -> set[str]:
        """The desktop files there are, which the service only reads when told to."""
        data = self.config_home.parent / ".local/share"
        known = {component for component, _ in self.keys}
        return {p.name for f in commands.FOLDERS for p in (data / f).glob("*.desktop")} - known

    @staticmethod
    def numbers(keys: Codes) -> list[int]:
        return [key[0] for key in keys]

    def call(self, service, _path, _interface, method, signature, *args) -> bool:
        if method == "doRegister" and args[1] in self.new_commands():
            self.defaults[args[1], "_launch"] = self.keys[args[1], "_launch"] = frozenset()
            return True
        if method == "doRegister" and tuple(args[1:3]) in self.defaults:
            self.keys.setdefault(tuple(args[1:3]), frozenset())
            return True
        if method != "setForeignShortcutKeys":
            return False
        assert (service, signature, args[0]) == ("org.kde.kglobalaccel", "asa(ai)", "4")
        action, count, codes = (args[1], args[2]), int(args[5]), [int(a) for a in args[6:]]
        assert len(codes) == 5 * count
        sequences = [codes[i + 1 : i + 5] for i in range(0, len(codes), 5)]
        self.keys[action] = frozenset(tuple(c for c in s if c) for s in sequences)
        self.calls.append(action)
        self.write()
        return True
