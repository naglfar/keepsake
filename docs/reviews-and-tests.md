# Reviews and tests, December 2026 and January 2027

In December 2026, Keepsake was reviewed four times, tried in virtual machines with a real
Plasma session, and reviewed twice more before the first beta. A seventh review followed after
1.0.0b2, of all that had been added since, an eighth of the files the user can add, and a
ninth of what else is saved since 1.0.0b3. This documents what was found and what became of it,
what was tested and how, and what was not. Everything listed here is closed, except for a few
minor points marked as open; ideas are in [ideas.md](ideas.md).

- [Summary](#summary)
- [First review: restore, speed, code](#first-review-restore-speed-code)
- [Second to fourth review: the fixes and undo](#second-to-fourth-review-the-fixes-and-undo)
- [Test in virtual machines](#test-in-virtual-machines)
- [Fifth and sixth review: before 1.0.0](#fifth-and-sixth-review-before-100)
- [Seventh review: what has been added since](#seventh-review-what-has-been-added-since)
- [Third test in virtual machines](#third-test-in-virtual-machines)
- [Eighth review: files the user adds](#eighth-review-files-the-user-adds)
- [Fourth test in virtual machines](#fourth-test-in-virtual-machines)
- [Ninth review: what else is saved since 1.0.0b3](#ninth-review-what-else-is-saved-since-100b3)
- [Fifth test in virtual machines](#fifth-test-in-virtual-machines)
- [Known limits and what was not tested](#known-limits-and-what-was-not-tested)
- [Repeating the test in virtual machines](#repeating-the-test-in-virtual-machines)

## Summary

| When | What | Findings |
|---|---|---|
| 18 December | Review of the restore, of speed and of the code (R, P, Q) | 38 |
| 22 December | Second review: are they really fixed? (N) | 13 |
| 22 December | Third review: undo as a whole (U) | 9 |
| 22 December | Fourth review: the fixes for undo together (V) | 9 |
| 22 and 23 December | Test in virtual machines, Plasma 5.27 to 6.8 (W) | 5 |
| 24 December | Fifth review: everything, before 1.0.0 (B, S, M) | 20 |
| 24 December | Sixth review: restoring the complete state (T) | 12 |
| 29 December | Seventh review: all changes since the sixth (X) | 10 |
| 29 December | Third test in virtual machines: all that is new since 1.0.0b2 (Y) | 3 |
| 31 December | Eighth review: files the user adds (Z) | 6 |
| 31 December | Fourth test in virtual machines: files the user adds (AA) | 1 |
| 1 January | Ninth review: what else is saved since 1.0.0b3 (AC) | 5 |
| 2 January | Fifth test in virtual machines: what was added since 1.0.0b3 (AB) | 2 |

The reviews were done by AI agents (Claude) that were given the code but not the reasoning
behind it; the more serious findings were reproduced before they were fixed. Where it was
possible, a fix came with a test that fails without it. The window itself has no
automated tests: it was driven offscreen by scripts, and by hand in the virtual machines.

The most valuable lesson: the problems found in the virtual machines, five at first, three more
in the third test, one in the fourth and two in the fifth, did not show in any of the automated tests, as these replace the Plasma session.
Several were easy to run into.

## First review: restore, speed, code

### Restore (R)

- **R1 Interrupted restore.** Ctrl+C, SIGTERM, SIGHUP or closing the window ended the process
  on the spot: the Plasma shell stayed stopped, files were half done. Requests to quit now
  end a restore in an orderly way, and the window stays open until it is over.
- **R2 Failure part-way without a word.** A full or read-only disk gave only an error number.
  The restore now says what was written and where the earlier versions are, and records it in
  `stopped.json`.
- **R3 The backup was not enough to undo a restore.** New files were not recorded, nor what
  update scripts changed, and the layout was backed up before the shell had written its last
  state. All of that is recorded now, and `keepsake undo` was built on it.
- **R4 Two restores in the same second** shared a backup folder, and the second replaced the
  originals. Each gets a folder of its own.
- **R5 Plasma shell outside systemd** was neither stopped nor mentioned, and later wrote its
  old layout back. It is found, stopped and started again.
- **R6 Other running services** might overwrite what was restored. Judged harmless for global
  shortcuts from reading the source, which was wrong: see W1.
- **R7 Settings files that are links** (dotfiles repositories) were replaced by files. They
  are written and backed up where the link leads.
- **R8 Odd archive entries**, such as the same path twice, stopped the restore after the
  settings had been written. They are skipped with a warning.
- **R9 Damaged metadata and truncated archives** gave a traceback. They are refused with a
  message, before anything is written.
- **R10 No size limits.** A made-up archive of 146 KB used 11.5 GB of memory. Settings files
  are limited, each and together; data files are streamed.
- **R11 Keys that are not UTF-8** crashed the notification and the output.
- **R12 A data folder that is itself a link** was saved as a link, without its contents.
- **R13 A store entry that claims a whole installation folder** was accepted; removing it
  later in Discover would have deleted everything in it. Paths must lie strictly below.
- **R14 The window after a failure** stayed on "Restoring". Early returns are reported.
- **R15 Timeouts and fsync.** A slow stop of the shell left it stopped; a silent service
  could block for minutes; settings were not synced to disk before replacing the old file.

Found to be sound: nothing can be written outside the data folders, writes are atomic, and
groups that are not restored stay byte for byte as they were.

### Speed (P)

Measured with a real home of 84,000 files.

- **P1 Time stamps with fractions** forced an extra header for every file: saving 20.1 → 9.3 s,
  opening 3.7 → 2.1 s.
- **P2 Folders checked again for every file:** writing 22.7 → 6.2 s, with the shell stopped.
- **P3 Every existing file read to compare it:** size and time decide now, 3.1 → 1.2 s.
- **P4 `plasmashell --version` started on every page and key press:** cached, 80 calls → 0.
- **P5 "Stop comparing" computed everything again:** 5.8 → 0.3 s.
- **P6 Preparing a backup:** 3.35 → 0.46 s.
- **P7 An index in the archive** would open it in 0.7 instead of 1.9 s. Built, but not merged:
  see [ideas.md](ideas.md).
- **P8 Names of settings read on every start:** the window is ready after 1.1 instead of 2.25 s.
- **P9 Quadratic key lookup in large KConfig files.** Not changed, as a real home needs only
  0.09 s: see [ideas.md](ideas.md).
- **P10 Archive entries searched for each path:** comparing 0.61 → 0.30 s.

### Code (Q)

- **Q1** Leaving out categories changed the plan that was shown; it works on a copy.
- **Q2, Q5** Logic moved from QML into Python without Qt (`views.py`), where it is tested.
- **Q3, Q4** Progress steps and notes are types instead of texts that were searched.
- **Q6** Layout logic moved out of the CLI, for the window to use later.
- **Q7, Q8, Q9** One shape for reports, one place that reads the archive's JSON, and a
  `Target` instead of twelve parameters.
- **Q10, Q11, Q12** Duplicates, leftovers and imprecise types removed.
- **Q13** Worker threads hand over a result instead of changing the window's state; expected
  failures are told from faults of Keepsake's own.

## Second to fourth review: the fixes and undo

### Second review: are the findings fixed? (N)

- **N1 Undo took away untouched files.** With update scripts that run programs, every file in
  `~/.config` that they had *not* changed was recorded as new. The most serious one.
- **N2 An unreadable file** in `~/.config` stopped such a restore half-way.
- **N3 Ticks for store entries** were lost in the window when changing pages, but still acted on.
- **N4 A request to quit while the shell was stopping** left it stopped.
- **N5 Linked files** were backed up only as links before the update scripts.
- **N6, N7, N8** More damaged or odd archives that gave a traceback or stopped a restore late.
- **N9** After an undo, the note about a new login and the notification of applications were
  missing.
- **N10 Undo synced every file to disk:** 2,000 files took 8.1 s, now 0.17 s. Settings are
  still synced.
- **N11** Color schemes in an archive had no limit together.
- **N12** The window could wait for work that the busy backend had silently refused.
- **N13** Notes and documentation.

### Third review: undo as a whole (U)

- **U1 A file overwritten without a copy.** After a restore the window still offered the old
  plan; restoring again replaced files changed since, and no backup had them. The restore
  looks again before it writes, and the result page leads on only by "Done" or "Undo".
- **U2 Undo took away what was added later.** A folder the restore had created went as a
  whole, with the user's own files in it. Every created path is recorded, and only those go.
- **U3 A stopped run hid the restore before it.** Undo finishes one that stopped, and passes
  over runs that changed nothing.
- **U4 Linked settings outside the home folder** were restored but not put back by undo.
- **U5 Undo replaced a link by a file** if the file had been moved into a dotfiles repository
  since. It writes through links the user has made.
- **U6** An update script that puts a file in the place of a link left nothing to undo.
- **U7** Launcher favorites changed before an interruption were not recorded.
- **U8 A damaged backup folder** gave a traceback, in the window already on the start page.
  Undo says what it cannot take back and does the rest.
- **U9 Half a copy** could stay in the backup when files were moved from another disk and
  that was cut short.

### Fourth review: the fixes together (V)

This review brought a model test: a small home goes through restores, undos and changes by
the user, with a failure at every place where something is written. More than 4,200 runs with
one failure each and 2,300 random sequences lost no content. A shorter version is part of the
test suite (`tests/test_undo_model.py`, see [details.md](details.md)); as a check, seven
earlier mistakes were put back in, and it found each of them.

- **V1 Undo took away the user's own settings** after Ctrl+C at the moment when files were
  backed up for the update scripts. A second undo brought them back.
- **V2** Files that a restore could have created, but did not, were taken away by undo if an
  application had made them later.
- **V3** After an interruption, undoing an undo could add a favorite that had never existed.
- **V4** Recording what the update scripts had done was not safe against failures itself.
- **V5** A data folder that is a link to a disk not mounted stopped the restore.
- **V6** Empty folders did not come back; something else in the place of a file stopped every
  undo.
- **V7** Wrong or unclear descriptions.
- **V8 A full disk before the update scripts** gave only a warning, and the scripts ran without
  a backup of what they change. Found by the model test.
- **V9** A file that a script creates through a dangling link stayed after an undo. Found by
  the model test.

Afterwards the code was tidied up without changing what it does: `apply.py` was split into
`apply`, `undo`, `backup_folder`, `running` and `disk`, and the three rules for symbolic links
are explained in one place, at the top of `apply.py`.

## Test in virtual machines

A backup from Kubuntu 24.04 (Plasma 5.27.12) was restored on Fedora KDE (Plasma 6.8.1), with
AppImages from 0.1.0a1 to 0.1.0a4. The backup had a panel at the top with extra widgets, a
color scheme of its own, focus that follows the mouse, a shortcut, favorites, and changes
in Dolphin and Konsole.

### Found and fixed (W)

- **W1 Shortcuts did not last.** KDE's shortcut service keeps all shortcuts in memory and
  writes them all whenever one changes, over what a restore or an undo has just written.
  After the restore, 15 shortcuts of KWin and the Plasma shell had their old keys again;
  after the undo, the restored one was back. Changed shortcuts are now also set in the
  running service, and work at once. Shortcuts at their default get the default of the new
  system. *Confirmed.*
- **W2 Undo had no effect any more** after one that was interrupted when everything was
  already written, and then finished by another. Both now count as one. *The fix was tested
  only automatically.*
- **W3 The Plasma shell did not come back** after several restores and undos in a row: systemd
  starts it three times a minute at most. That count is reset before each start. *Confirmed
  with five undos in a row.*
- **W4 A full disk was noticed only after the settings had been written.** All backups are
  made before anything is changed. *Confirmed.*
- **W5 Restoring a single panel from Plasma 5 could delete another one.** The copied panel
  named its system tray by the old number, and Plasma 6 takes over and deletes whatever has
  that number. The tray is copied too, under a new number. Found while preparing the test.
  *Confirmed.*

Smaller things that came up: undoing an undo is named for what it does ("Bringing back the
restore of …"), all restores can be listed and undone in the window, all changed defaults can
be decided at once, ids that `kconf_update` notes for the wrong file are ignored, dialogs are
no longer as wide as the window, and expected errors come without a traceback.

### Confirmed in a real session

- Restore and undo, on the command line and in the window; the panels, the color scheme and
  the shortcuts are right at once and after a new login.
- The real update scripts of Plasma and Dolphin run on the restored settings: Dolphin's hidden
  status bar, stored differently since 25.04, stayed hidden, and the panel does not float.
- Applications that are open change their colors at once, and so does Keepsake's window.
- The user's own changes between a restore and its undo: color schemes saved and installed
  since stay, and a `kwinrc` that was moved and linked stays a link, with the old content.
- A restore interrupted while the update scripts ran, and one while the shell started: the
  shell came back, the message was right, and undo took the restore back.
- A Plasma shell that runs outside systemd.
- A disk without room for the backups: "Nothing was changed".
- A single panel added next to the existing one, and its undo.

## Fifth and sixth review: before 1.0.0

### Fifth review: everything (B, S, M)

One finding that had to be fixed before a release (B), five that should be (S), and minor
ones (M).

- **B1 Closing the terminal left the Plasma shell stopped.** During a restore or an undo, the
  next line of progress could not be printed any more, and that error came before the start
  of the shell. The shell is started first now, whatever happens to the output.
- **S1 A setting changed since the backup stayed** if it was at its default when the backup
  was made, and the restore said that the system already matched. A restore now brings back
  the complete state of the backup, see "Restoring" in [details.md](details.md).
- **S2 "The latest" automatic backup went by the local time,** and was the wrong one after
  the change from summer time or a journey west. The backups are numbered.
- **S3 One unreadable settings file blocked the window** at "Reading your settings…". Such a
  file is left out with a warning, and if reading fails altogether, a page gives the reason
  and offers to try again.
- **S4 Saving in the window could replace a backup without asking,** if the file dialog did
  not add the file extension itself. Keepsake asks.
- **S5 `--json` did not always print JSON,** and `undo` printed two kinds without saying which.
  It is always one object, with a name for the outcome.
- **M1** Saving with no category ticked saved all of them.
- **M2** The window could not restore only store entries or changed defaults.
- **M5** One unreadable file stopped the whole backup.
- **M6** Ctrl+D at a question gave a traceback.
- **M12** Two restores or undos could run at the same time, such as in the window and in a
  terminal. A lock prevents it.

Minor, fixed since:

- **M3** A Plasma shell outside systemd was reported as started without checking that it runs.
- **M4** A settings file that two categories share, such as `kdeglobals`, was counted twice in
  the result.
- **M7** A made-up layout with a screen number like `--1` gave a traceback, before anything was
  written.
- **M8** A backup made with `/` as the home folder got wrong paths when restored.
- **M9** If only the note about the last backup could not be written, saving reported an error
  although the backup was complete.
- **M10** Closing the window during a save left a hidden temporary file next to the backup. The
  window now stays open until it is written.
- **M11** Restoring only the shortcuts of an older backup also ran KWin's update scripts for
  other settings.
- **M14** Some areas are not saved, and nothing said so. Most have been added since, and the README
  names the others.

- **M13** The name `keepsake` may be taken on PyPI. That does not matter, as there is no release
  there: Keepsake comes as an AppImage.

### Sixth review: restoring the complete state (T)

The change for S1 was reviewed on its own before it was committed, as it lets a restore
remove settings. Undo brought everything back in every attempt.

- **T1 The user's own shortcut could lose its key** to another action that was put back to its
  default. The user's shortcut keeps it.
- **T2 Touchpads under X11 and graphics tablets** the backup did not know were put back to their
  defaults. They are left alone, as other input devices were already.
- **T3 A link that led nowhere when saving,** such as to a disk not mounted, counted as "all at
  the default", and a restore would have reset everything in that file. It counts as not
  looked at.
- **Nine minor ones.** Among those fixed: a question about a changed default shows the value set
  here now, Dolphin's note of its version stays, the single colors of a color scheme no
  longer fill the list, and `diff` and `--json` give the reason for a reset. Five gaps in the
  tests, found by putting mistakes in, were closed.

It also led to a decision: an application first used after the backup was made is left out by
default, with the reason, instead of being emptied. On another computer, settings such as the
keyboard layout do go back to their default; they are listed before, and the category can be
left out.

## Seventh review: what has been added since

All changes since the sixth review (54 commits, about 7,900 lines): files that settings name,
notifications, power management, system-specific settings, programs and autostart, activities, the
user's own applications, KDE Connect, Fcitx 5 and much of the window. The two serious findings
and the three medium ones were reproduced a second time, apart from the review.

Serious, in no release:

- **X1 The settings of spell checking were damaged.** Qt writes `KDE/Sonnet.conf` and escapes values in
  another way than KConfig. An ignored word with a quotation mark swallowed all lines after it,
  and words from Plasma 5 lost their umlauts. The values of such files are now kept as they are.
- **X2 Two activities of a backup became one** if the current one was not here and the one here was
  the match of another: it was renamed, and both desktops were in it. No two get the same match any
  more. In 1.0.0b1 and 1.0.0b2, the desktops were put together, but nothing was renamed.

Medium:

- **X3 Files that only this system has were emptied:** the settings of a notification, search plugin or
  audio format, also with a backup from another system, where the program may never have been
  installed. An API key was lost that way. They stay now. In 1.0.0b1 and 1.0.0b2 as well.
- **X4 A changed application of another system replaced the one here,** with a command that may not work
  here, or any other in a made-up backup. It is system-specific now, and says what it replaces.
- **X5 Scripts could be put where they run by themselves,** such as in `~/.bashrc.d`, although
  [details.md](details.md) said otherwise. From another system, those in hidden folders are only
  restored on request. In 1.0.0b1 and 1.0.0b2 as well.

Minor:

- **X6** The subpixel order was left out of `fonts.conf` without a word.
- **X7** Old entries among the region settings gave a wrong warning.
- **X8** Fcitx was not told of an undo that takes away its folder.
- **X9** A linked folder was named as skipped, although its files were restored.
- **X10** Qt complained when the window started. It came from the list in the question before an undo.

Noticed while fixing them: the unit for file sizes was not saved (X11), and new folders were
counted as files (X12).

Found to be sound: a restore of nearly everything, repeated and undone, left the home folder byte
for byte as it was, with its links and modes. Backups of 1.0.0b1 and 1.0.0b2 are read in full.
The keys of KDE Connect are never saved.

Not read: the modules for the names of settings, most of the window, translations and tools.

## Third test in virtual machines

On 29 December, from the live system of Kubuntu 24.04 (Plasma 5.27.12) on Fedora KDE, with an
AppImage of the code after the seventh review. `tools/vm_test.py` was written for it: it sets up
settings of about 30 kinds, two activities, the panel and a shortcut, and compares files and the
running session afterward.

### Found and fixed (Y)

- **Y1 The user's shortcut for "Present Windows" was lost** with a backup of Plasma 5, and the default
  came back at the next login. One of KWin's update scripts takes these shortcuts away as a whole,
  although KWin has that effect again. They are added again after the scripts, and after an undo.
  *Confirmed.*
- **Y2 An undo left the restored color scheme in use** after a new login. Plasma applies a scheme
  again if its checksum has changed, and moves its name to `kdedefaults/kdeglobals`, which an undo
  did not change. A scheme moved like that was also missing in a new backup. *The undo is confirmed,
  saving only in automated tests.*
- **Y3 Fcitx crashed when a restore was undone.** Its command to reset the input methods, which
  Keepsake used, looks for a group that it has just deleted if there is more than one keyboard layout.
  It gets the layouts in another way now. *Confirmed in the fourth test.*

By their code, 1.0.0b1 and 1.0.0b2 have Y1 and Y2 as well.

### Confirmed

- All 41 checks after a restore with what is system-specific left out, and all 40 after its undo.
  Fcitx did not run then.
- All 42 after a restore with everything turned on, with a running Fcitx, which still had the restored
  input methods after a new login. After its undo, all was back, but Fcitx had crashed (Y3).
- Two activities with their own desktops, although the current one was missing on the new system.
- A missing folder for documents that is created, and a language that is missing and stays out.

What Keepsake would change again after a restore is written by Plasma itself: Plasma 6 moves the
system tray of Plasma 5 into its panel, and the colors are applied again at login.

## Eighth review: files the user adds

Of saving and restoring files that the user has added ([details.md](details.md)), before the window
had them. No way was found to lose data or to write outside of the added folder. All six are fixed,
each with a test that fails without the fix.

- **Z1 Every plan became slower,** as links were followed for each saved file.
- **Z2 `diff` said the opposite of `restore`** about what would be restored.
- **Z3 Keys and files that run by themselves were not recognized** if the folders for settings and
  data are in other places than usual.
- **Z4 A file name that is not UTF-8 broke the list.**
- **Z5 A link to a file that Keepsake looks after** was saved a second time.
- **Z6 A folder and a file in it,** added with one command, were both on the list.

Left as they are: a link may lead out of the home folder, and a file of more than 16 MB that gets
shorter while it is saved stops the backup.

## Fourth test in virtual machines

On 31 December, again from Kubuntu 24.04 (Plasma 5.27) on Fedora KDE, with files the user adds and
everything that `tools/vm_test.py` sets up.

- **AA1 Fcitx kept the restored input methods in its file after an undo.** It had taken them out, but
  does not write `profile` when a group is removed, only when it ends. After a crash they would have
  been back. After a restore, the old group stayed in the file in the same way. *Fixed, and tried
  with a real Fcitx in a session of its own, not yet in a virtual machine.*

Confirmed: all 45 checks after a restore, with the added folder and the file in `~/.ssh` restored and
what else is system-specific left out, and 43 of 44 after its undo, all but AA1. The added files were
gone from the list again. A file that was only on the new system stayed. Fcitx no longer crashes at
an undo (Y3).

## Ninth review: what else is saved since 1.0.0b3

Of places, bookmarks, Dolphin's display style, icons and add-ons, entries of the context menu and the
suggestions for files to add, before the fifth test. No way was found to lose data or to write outside
of the folders. All but one are fixed, each with a test.

- **AC1 A script beside its entry of the context menu was called missing,** although the same restore
  brings it.
- **AC2 A file with thousands of folders in each other** ended the restore with an error, instead of being
  left out.
- **AC3 Merging places is quadratic.** *Left as it is, as P9: 1000 places take 0.01 seconds.*
- **AC4 Entities were not noticed in a file in UTF-16,** with which a small one could fill the memory.
- **AC5 A name in CDATA** got additional spaces.

## Fifth test in virtual machines

On 2 January 2027, again from Kubuntu 24.04 on Fedora KDE, with what was added since 1.0.0b3: places,
bookmarks, Dolphin's display style, icons in the panel, Kate's color themes, pages of the System
Monitor, window rules and scripts beside entries of the context menu.

- **AB1 Places were not restored if their file does not declare KDE's prefixes.** KDE declares them
  (`xmlns:bookmark`) only in files it creates itself, but reads and writes any. Keepsake took such a
  file for a damaged one and left it out. The same went for bookmarks. Here the file was one that the
  test script had begun. *Fixed.*

- **AB2 Places led to the folders from before the restore.** If the same restore sets other folders for
  documents and the like, such as `~/Papers` instead of `~/Dokumente`, KDE's own places for them still
  led to the old ones. Found in the second run, as Keepsake would have changed the places once more.
  *Fixed.*

Two more errors were in the script: it read the places in the same way, and it did not know the icon
in the panel once Plasma had made a copy of its file. Dolphin did not move its display style by being
opened, so the script now does that itself.

Confirmed in a second run, with AB1 fixed: all 66 checks after a restore and a new login, and all 66 after
the undo, also of a display style that had been moved. Fcitx did not run.

## Known limits and what was not tested

- **SIGKILL or a power cut** during a restore. Settings files are synced and replaced as a
  whole, but the run leaves no note that it was cut off.
- **A disk that is full at the very moment** something just done is to be recorded: files made
  by update scripts, or changed favorites, may then stay after an undo. Nothing is lost.
- **Update scripts that change files in subfolders** or outside `~/.config` and
  `~/.local/state`: see [details.md](details.md).
- **An application's shortcut from Plasma 5** that is changed again before the next login: the
  restored one returns at that login.
- **Archives have no checksum** for each entry; a damaged one is noticed when it is read.
- Only in automated tests: undo with the backups on another disk, more than one screen, store
  entries with installers, archives that are damaged or made to harm.
- Also only in automated tests so far: some fixes of the fifth to seventh review, and of what has been
  added after 1.0.0b2, KDE Connect with a real phone and typing with a restored input method. The
  steps below cover the most important ones.
- Only one pair of versions (5.27 to 6.8) and of distributions was tested.

## Repeating the test in virtual machines

Worth doing for a new major version of Plasma, or after changes to restore, undo or the
handling of the session. **Only in virtual machines, never on a system in use.**

### Preparation

Two machines, each with Plasma: an *old* one, where the backup is made, and a *new* one with a newer
Plasma, where it is restored. A live system does for the old one. `tools/vm_test.py` does most of
the work. Build the AppImage ([appimage.md](appimage.md)), and put all that is needed into a folder
that the machines share:

```bash
python3 tools/vm_test.py pack ~/shared/keepsake-test
```

It refuses an AppImage that is older than the code. Saving, restoring and undoing is done with that
AppImage, in the window or on the command line: the script only sets up and compares.

On the **old** one, in that folder:

```bash
python3 vm_test.py prepare
```

It changes settings of all kinds, adds the activity "Work", and names the few things that are to be
done by hand, as only then the files are those that Plasma writes. All it says is also in
`~/keepsake-test/log.txt`. Then save into the shared folder, for example with
`~/keepsake-test/keepsake-gui`, best after a change to "Work" (Meta+Tab). As long as nothing changes
in what is saved, that backup can be used again, without the old machine.

On the **new** one, it sets *other* settings and says what to do next: log out and in, take a snapshot
to return to, restore. Fcitx 5 should run, if that is to be tested:

```bash
python3 vm_test.py start
```

After the restore, after a new login, and after an undo with `--undone`, it compares the files and
what the running session says with what was set. What is only restored if you turn it on is right
either way: there it says "restored" or "left out", to compare with your switches. It also lists what
Keepsake would still change:

```bash
python3 ~/keepsake-test/vm_test.py check
```

It starts an icon's script, opens Dolphin for some seconds, and then moves Dolphin's display style to
another place, as Dolphin does when the style is changed. An undo has to find it there, so check
before each undo. At the end it says what to look at.

It only works in virtual machines. `~/keepsake-test` has the AppImage as `keepsake` and
`keepsake-gui`. The steps below are for what it cannot tell: how all of it looks, and special cases.
To compare all files, keep a copy before the restore:

```bash
mkdir ~/before && cp -a ~/.config ~/.local ~/before/
```

```bash
diff -rq --no-dereference -x keepsake ~/before/.config ~/.config
```

Window sizes, recent files and caches always differ. Suspicious is what is missing, and every
setting that was chosen on purpose.

### 1. Restore and undo

```bash
keepsake restore -n ~/old.keepsake.tar.gz
```

- The preview lists `.upd` files under "Migrations the backup missed"; otherwise this does not
  test the update scripts.
- After `keepsake restore ~/old.keepsake.tar.gz`: panel and desktop disappear for a moment and
  come back by themselves. There is no unexpected warning. The settings are those of the old
  system, and shortcuts work at once, also the one for the command.
- The same is still true after logging out and in. This matters: services write their files
  at that time.
- The new folder in `~/.local/state/keepsake/backups` holds only files that have really
  changed, and `absent.json` nothing that was there before.
- `keepsake undo -n` names what `keepsake undo` then does. All is as before, also after
  logging out and in. Another `keepsake undo` brings the restore back.

Then the same on one machine, to go back to an earlier state: save a backup, change settings of
several categories that were at their default (window behavior, a shortcut, the keyboard
layout), add a color scheme, and use an application for the first time. Restoring the backup:

- lists these settings as "at the default in the backup" and puts them back, the shortcut at
  once and also after a new login,
- leaves the color scheme, and leaves out the application with the reason,
- and a second restore says that the system already matches.

### 2. With changes in between

After a restore, save a color scheme and install another one, start an application that makes
a new file in `~/.config`, and move a settings file elsewhere:

```bash
mkdir -p ~/dotfiles && mv ~/.config/kwinrc ~/dotfiles/ && ln -s ~/dotfiles/kwinrc ~/.config/kwinrc
```

Undo must leave the new files alone and name those in restored folders under "To keep".
`kwinrc` must still be a link, with the old content where it leads.

### 3. In the window

- The window cannot be closed during a restore, and stays open when the shell restarts.
- On the result page the sidebar is disabled. "Undo" and "Bring it back" work from there and
  from the start page, and the start page shows the new state after "Done".
- "Automatic backups" lists each restore once: from before it, or from before its undo.

### 4. Interruptions

With different times, to hit different moments, and from the snapshot each time:

```bash
timeout -s INT 1 keepsake restore --yes --changed-defaults keep --store list ~/old.keepsake.tar.gz
```

- **The Plasma shell runs again every time.** This is the most important point.
- The message says how far it got, and `keepsake undo` returns to the state before.

The same with `timeout -s INT 1 keepsake undo --yes` after a complete restore: a second
`keepsake undo` finishes it, and a third brings the restore back.

Close the Konsole window while a restore writes files, and another time during an undo. The
Plasma shell must run again here as well, although nothing can be printed any more.

Several in a row must not run into systemd's limit for starting the shell:

```bash
for i in 1 2 3 4 5; do keepsake undo --yes; sleep 3; done
```

### 5. Special cases

**Shell outside systemd.** Restore and undo work, and one shell runs afterwards
(`pgrep -c -u "$USER" -x plasmashell`):

```bash
systemctl --user stop plasma-plasmashell.service; setsid plasmashell >/dev/null 2>&1 &
```

**Full disk.** The restore stops with "Nothing was changed":

```bash
sudo mount -t tmpfs -o size=64k,uid=$(id -u),mode=700 tmpfs ~/.local/state/keepsake
```

**Backups on another disk.** The same with `size=500m`: restore, undo and its undo work.
Afterwards `sudo umount ~/.local/state/keepsake`; backups made there are gone then.

**A single panel.** `layout show` tells its number. It appears next to the existing panels,
which stay as they are, also after a new login, and undo removes only the new one:

```bash
keepsake layout show ~/old.keepsake.tar.gz
```

```bash
keepsake layout restore --panel ID --screen 0 --edge right ~/old.keepsake.tar.gz
```

### 6. What has been added since

Tried once, on 25 December 2026, from Kubuntu 24.04 (Plasma 5.27.12) on Fedora KDE. Confirmed:
the script with a shortcut, also with another version there; the wallpaper from the home folder;
the clipboard's action; notifications; all of it after a new login, and undone. Found there:
the clipboard's actions were looked for in the wrong file, buttons were in English in the
AppImage, and without its icon theme the panels had hardly any icons. Confirmed in a second
run: the current icons stay if the theme is missing, Kubuntu's wallpaper is on the lock screen,
the screen locks after the restored time, and the power button does what was set.

On the **old** machine, before saving, all in System Settings unless it says otherwise:

- a script `~/scripts/hello.sh` with a global shortcut:

```bash
mkdir -p ~/scripts && printf '#!/bin/sh\nnotify-send "Hello from the old system"\n' > ~/scripts/hello.sh && chmod +x ~/scripts/hello.sh
```

- notifications: another position of the popups, and none for one application
- power management: the screen turns off after another time, the power button does something
  else, on battery as well
- screen lock: another time, and a picture from the home folder as wallpaper
- search: one plugin off, the search in the middle of the screen, no history
- clipboard (its settings are in the menu of its widget): another number of entries, and an
  action with a command
- session: start with an empty session; sound: another step for the volume keys

On the **new** one, put another `~/scripts/hello.sh` with a text of its own. Then:

- The page "Shortcuts" marks the script, in the sidebar and on the page. Without its switch, the
  script here stays; with it, the one from the backup is there, still executable, and undo
  brings back the other.
- The script's shortcut works at once, and still after a new login.
- At once, without a new login: the times for the screen and the lock (short ones are easy to
  try), the wallpaper of the lock screen, and from Plasma 6.3 the number of clipboard entries.
- System Settings shows the restored values on all these pages. After a new login they are
  still there, KRunner has them, and no application of the last session starts.
- A wallpaper of the old distribution, chosen for the lock screen or the desktop, is shown, and is
  now in `~/.local/share/wallpapers`. One that was only preselected is that of the new system.
- A sound theme installed from a file, or one of the old distribution, is chosen in System Settings
  and plays there. A sound of your own for a single notification is played with it.
- An undo takes all of it back, again at once where the restore did.
- From Plasma 5.27: the profiles of the power management arrive although Plasma 6 names them
  differently, and the search history stays off.

In the window: the buttons of the dialogs are in the user's language, settings have readable
names and values, the sidebar comes back when a narrow window gets wide again, and closing
the window while a backup is written says that it is not finished.

### 7. What has been added after 1.0.0b2

`vm_test.py` sets up and checks most of it, see [Third test](#third-test-in-virtual-machines). To
look at besides, which has not been noted for that test:

- What is system-specific is marked and left out: autostart, Konsole's changed entry, KWallet and
  the proxy. With the switches it is restored.
- Both activities have their own desktops, at once and after a new login: the one of "Work" is red.
- The switch "Create missing folders" makes the folder. After a new login it still is "Documents".
- The command from "Open With" is offered for text files, at once.
- Typing with the second input method still works after a new login.
- GTK applications have the theme at once, and all applications the font.
- The plan says that a language is missing, and the dates stay as they are.
- With a real phone: after pairing it again and a new login, its command for KDE Connect is there.

### 8. Files you add

`vm_test.py` adds a folder and a file in `~/.ssh` on the old system, and `check` says whether each
was restored or left out. On the new system the folder has another version of one file, and one of
its own, which has to stay. To look at besides:

- On the old system, "Added files" lists both, the one in `~/.ssh` with a warning, and suggests
  `~/.config/keepsake-suggestedrc`. The plus adds it, the cross takes it off again.
- "Add files" and "Add folder" open the dialog of the desktop in `~/.config`, with hidden files within
  reach. Choosing several files at once works, also with one that Keepsake saves anyway.
- On the new system, both have a switch that is off, as the backup is from another system. The folder
  says that a file is different here, and that one names the home folder of the old system.
- Without the switches, nothing of them changes. With them, both are on the list there from then on.
- An undo brings back the other version, and takes both off the list.

### If something is wrong

Before returning to the snapshot, keep the output, `~/.local/state/keepsake`, the comparison
with `~/before`, and for trouble with the shell its log:

```bash
journalctl --user -u plasma-plasmashell.service --since "10 minutes ago"
```
