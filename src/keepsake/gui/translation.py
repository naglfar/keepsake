"""The functions of i18n.py for QML, under the same names as in KDE's programs, which have
them from KLocalizedContext."""

from collections.abc import Callable

from PySide6.QtCore import QObject, Slot
from PySide6.QtQml import QQmlApplicationEngine

from keepsake.i18n import fill_numbered, i18n, i18nc, i18ncp, i18np

MOST_VALUES = 6
"""How many values a text can take (``%1`` to ``%6``)."""


def _callable(name: str, texts: int, function: Callable[..., str]) -> Callable[..., str]:
    """Make a method callable from QML as ``name``, with ``texts`` strings and any number
    of values: Qt needs each number of arguments declared."""
    for count in range(MOST_VALUES + 1):
        arguments = ["QString"] * texts + ["QVariant"] * count
        function = Slot(*arguments, name=name, result="QString")(function)
    return function


class Translation(QObject):
    """``i18n("Saved %1", name)`` and ``i18np("%1 file", "%1 files", n)`` for QML. The
    number of the plural forms is also the first value."""

    def _i18n(self, text: str, *values: object) -> str:
        return fill_numbered(i18n(text), values)

    def _i18nc(self, context: str, text: str, *values: object) -> str:
        return fill_numbered(i18nc(context, text), values)

    def _i18np(self, singular: str, plural: str, *values: object) -> str:
        return fill_numbered(i18np(singular, plural, _count(values)), values)

    def _i18ncp(self, context: str, singular: str, plural: str, *values: object) -> str:
        return fill_numbered(i18ncp(context, singular, plural, _count(values)), values)

    i18n = _callable("i18n", 1, _i18n)
    i18nc = _callable("i18nc", 2, _i18nc)
    i18np = _callable("i18np", 2, _i18np)
    i18ncp = _callable("i18ncp", 3, _i18ncp)


def _count(values: tuple[object, ...]) -> int:
    # Undefined while a page is being built or taken down; it is asked again after that.
    return int(values[0]) if values and isinstance(values[0], int | float) else 0


def install(engine: QQmlApplicationEngine) -> None:
    """Make the functions known in all QML of the engine; before it loads any."""
    # The engine does not take ownership of a context object, so as its child it lives on.
    engine.rootContext().setContextObject(Translation(engine))
