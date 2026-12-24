"""What a restore, a layout change and an undo have in common while they run: the steps
they report, their result, and how they handle requests to quit and the Plasma shell."""

import contextlib
import fcntl
import functools
import inspect
import os
import signal
import threading
from collections.abc import Callable, Generator
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Literal, ParamSpec, Protocol, TypeVar

from keepsake import session
from keepsake.i18n import i18n, mark


class Step(Enum):
    """The steps of a restore, in order, each with its share of one progress bar across
    the whole restore: writing files is by far the longest part."""

    BACK_UP = (mark("Backing up the files that change"), 0.03)
    STOP_SHELL = (mark("Stopping the Plasma shell"), 0.03)
    SETTINGS = (mark("Writing settings"), 0.04)
    FILES = (mark("Writing files"), 0.77)
    FAVORITES = (mark("Updating launcher favorites"), 0.02)
    MIGRATIONS = (mark("Bringing the restored settings up to date"), 0.02)
    SHORTCUTS = (mark("Setting global shortcuts"), 0.01)
    START_SHELL = (mark("Starting the Plasma shell"), 0.04)
    INSTALLER = (mark("Starting the installer of {name}"), 0.02)
    NOTIFY = (mark("Telling running applications"), 0.02)

    def __init__(self, label: str, share: float) -> None:
        self.label = label
        self.share = share

    def text(self, detail: str = "") -> str:
        """The step in words; ``detail`` names what it is about, such as an installer's
        entry."""
        return i18n(self.label, name=detail)

    @property
    def span(self) -> tuple[float, float]:
        """Where this step starts and ends on the bar, from 0 to 1."""
        steps = list(Step)
        start = sum(s.share for s in steps[: steps.index(self)])
        return start, start + self.share


class Progress(Protocol):
    """Told what a restore is doing: ``done`` of ``total`` (0 when a step cannot be
    counted); ``detail`` names what the step is about, such as an installer's entry.
    Passed by position only, so an implementation may name them as it likes."""

    def __call__(self, step: Step, done: int, total: int, detail: str = "", /) -> None: ...


# Ways to be asked to quit: Ctrl+C, a plain kill, the terminal closing.
QUIT_SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


def quiet(_step: Step, _done: int, _total: int, _detail: str = "") -> None:
    pass


P = ParamSpec("P")


R = TypeVar("R")


def finish_on_quit(function: Callable[P, R]) -> Callable[P, R]:
    """A request to quit while files are written stops the work as Ctrl+C does, so the
    ``finally`` that starts the Plasma shell again still runs; by default SIGTERM and
    SIGHUP end the process on the spot and leave the shell stopped. Requests after the
    first are ignored until the work is over, so a second Ctrl+C cannot skip the restart.

    Only the main thread receives signals; the GUI runs this in a worker and keeps
    itself open until it is done."""

    @functools.wraps(function)
    def guarded(*args: P.args, **kwargs: P.kwargs) -> R:
        if threading.current_thread() is not threading.main_thread():
            return function(*args, **kwargs)
        asked: list[int] = []

        def quit_requested(number: int, _frame: object) -> None:
            if not asked:
                asked.append(number)
                raise KeyboardInterrupt

        before = {number: signal.signal(number, quit_requested) for number in QUIT_SIGNALS}
        try:
            return function(*args, **kwargs)
        finally:
            for number, handler in before.items():
                signal.signal(number, signal.SIG_DFL if handler is None else handler)

    return guarded


class UnderWayError(OSError):
    """Another restore, undo or layout change is running."""


def one_at_a_time(function: Callable[P, R]) -> Callable[P, R]:
    """Only one of the decorated functions runs at a time, also in different processes, such as
    the window and a terminal: two at once would stop and start the shell for each other, and
    undo might take a backup folder for complete that is still being filled. They are given a
    ``state_home``, where a lock file is kept. The system lets go of the lock when the process
    ends, however that happens; the programs started here do not inherit it."""
    signature = inspect.signature(function)

    @functools.wraps(function)
    def guarded(*args: P.args, **kwargs: P.kwargs) -> R:
        state_home = signature.bind(*args, **kwargs).arguments["state_home"]
        with _locked(state_home / "keepsake"):
            return function(*args, **kwargs)

    return guarded


@contextlib.contextmanager
def _locked(folder: Path) -> Generator[None, None, None]:
    try:
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        descriptor = os.open(folder / "lock", os.O_RDWR | os.O_CREAT, 0o600)
    except OSError:  # a full disk, for one: what follows says so in its own words
        yield
        return
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise UnderWayError(
                i18n("another restore or undo is under way. Try again when it is done")
            ) from None
        except OSError:  # a file system without locks
            pass
        yield
    finally:
        os.close(descriptor)


@dataclass
class Result:
    backup: Path
    config_files: list[str] = field(default_factory=list)
    data_files: int = 0
    store_installed: list[str] = field(default_factory=list)
    installers_started: list[str] = field(default_factory=list)
    """Entries whose installer ran; it may still be busy in a window of its own."""
    incomplete: list[str] = field(default_factory=list)
    favorites_changed: int = 0
    migrations_run: int = 0
    plasmashell_restarted: bool = False
    kwin_reconfigured: bool = False
    shortcuts: Literal["", "set", "login", "file"] = ""
    """What became of changed global shortcuts: in use now (``set``), some only after the
    next login, or only written to the file, where the session may overwrite them."""
    notified: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    planned_config_files: int = 0
    planned_data_files: int = 0
    error: str | None = None
    """Why the restore stopped part-way; None when it ran to the end."""
    removed: list[str] = field(default_factory=list)
    """Undo: what the undone restore had created, moved into this backup."""


class RestoreError(Exception):
    """A restore that stopped part-way. ``result`` says what was written until then; the
    previous versions of those files are in ``result.backup``."""

    def __init__(self, result: Result, cause: BaseException) -> None:
        self.result = result
        self.interrupted = isinstance(cause, KeyboardInterrupt)
        super().__init__(i18n("interrupted") if self.interrupted else describe(cause))


def describe(error: BaseException) -> str:
    """An error in words for the user. Python's text for a failed copy has a number and
    both paths; what counts is the reason and where it failed: at the target."""
    if isinstance(error, OSError) and error.strerror:
        place = error.filename2 or error.filename
        return f"{error.strerror}: {place}" if place else error.strerror
    return str(error) or type(error).__name__


@contextlib.contextmanager
def quit_held() -> Generator[None, None, None]:
    """A request to quit that arrives in the block waits until it is over, and is then
    handled as usual: starting the shell again must not be cut short. Held by a handler
    that only notes it; an ignored signal would be inherited by a shell started here."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    held: list[int] = []
    before = {n: signal.signal(n, lambda number, _: held.append(number)) for n in QUIT_SIGNALS}
    try:
        yield
    finally:
        for number, handler in before.items():
            signal.signal(number, signal.SIG_DFL if handler is None else handler)
        if held:
            signal.raise_signal(held[0])


@contextlib.contextmanager
def shell_stopped(
    shell: session.Shell | None,
    result: Result,
    progress: Progress,
    not_stopped: str = "",
) -> Generator[None, None, None]:
    """Stops Plasma shell for the block and restarts it afterwards, also when the block
    fails or the stop itself is interrupted. If it does not stop, a warning says so:
    ``not_stopped``, or that of a restore."""
    if shell is None:
        yield
        return
    try:
        progress(Step.STOP_SHELL, 0, 0)
        if not session.stop_plasmashell(shell):
            result.warnings.append(
                not_stopped
                or i18n("could not stop the Plasma shell, so panels may need a re-login")
            )
        yield
    finally:
        with quit_held():
            # Whatever happens to the message, the shell has to start: the terminal it goes to
            # may be gone.
            with contextlib.suppress(Exception):
                progress(Step.START_SHELL, 0, 0)
            result.plasmashell_restarted = session.start_plasmashell(shell)
        if not result.plasmashell_restarted:
            result.warnings.append(
                i18n(
                    "could not start the Plasma shell again. Panels and desktop come back with "
                    "“{command}” or at the next login",
                    command=session.start_command(shell),
                )
            )
