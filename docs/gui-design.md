# GUI structure

Proposal for the Keepsake GUI after the first prototype (two FormCard pages behind a
bottom tab bar: functional, but not like a KDE application). Based on a look at how KDE
and other tools structure comparable flows.

## What others do

| Tool | Structure | Worth taking | Not for us |
|---|---|---|---|
| Global Theme KCM (`plasma-workspace/kcms/lookandfeel`) | Grid of themes; applying opens one `Kirigami.Dialog` "Apply …?" holding the "what to apply" checkboxes, with a warning `InlineMessage` when a destructive option is ticked | One confirmation, with warnings next to the option that causes them | |
| Discover (`qml/UpdatesPage.qml`) | `ListView` sectioned with `ListSectionHeader`; checkbox rows that expand inline for details; footer with select all/none and totals; the primary action in `page.actions`; a `states:` block swaps content and actions while running; errors as `InlineMessage` in the page header | The review list, the running state in the page itself, no popups | |
| plasma-welcome | Wizard: pages in order, Back/Next footer with page indicator | | A wizard: the HIG keeps it for complex first-run setup |
| Kup | Overview of plans; a plan opens a `KPageWidget` editor; progress goes to Plasma's job tracker (KJob), not into the window | Progress in the Task Manager and notifications for the long step | |
| Timeshift | Restore computes a dry run, lists what changes, then a separate warning page before the irreversible step | Plan first, irreversible step announced on its own | The plan as a raw file list |
| macOS Migration Assistant | Category checkboxes with size, disclosure to item level; conflicts sit inline on the item they concern, with a preselected answer | Categories with disclosure; decisions inline, no separate conflicts step | Full-screen wizard |
| Windows settings restore | Missing apps do not block; they come back as placeholders that install on click | Missing store items and apps never block a restore | |
| Pika Backup, Déjà Dup | Calm status header with one primary action; restore means opening the archive in a file manager | The status header on the save page | No plan, no scope: the main complaint about both |

KDE HIG: `NavigationTabBar` for up to five destinations (at the top on desktop); linear
flows as pages on the page stack with back navigation; a progress indicator for anything
over a second, determinate where possible; dialogs only for a decision that has to come
first, `PromptDialog` for do/don't; success shown by the changed interface, not by a
"done" message.

## Proposal

**Navigation.** Keep two destinations, Save and Restore, in a `NavigationTabBar` at the
top. Restore is a short linear flow on the page stack: open → review → running → result.

**Save page.**
- A status header: the last backup (date, file, size) and the primary action "Save…" in
  the page's actions, not as a form row.
- Categories as checkbox rows with a disclosure for details: which settings files, which
  folders, how many files and how large.
- Store items: the switch "include their files", with the items that stay references
  listed under it.
- After saving, the header changes to the new backup; no message box.

**Restore: open.** A `PlaceholderMessage` with "Open a backup…"; later a list of recent
backups.

**Restore: review** (Discover-style).
- A sectioned list, one section per category. Rows expand to details (files, key counts);
  later the changes per key, described by meaning, with "show raw keys" for those who
  want it.
- Decisions on changed defaults sit inline as choice rows on their category. A header
  message counts the open ones ("2 decisions need your attention"), and Restore stays
  disabled until they are answered.
- Store items: checkbox rows for those in the backup (select all/none in the footer),
  "Show in Discover" for the others. They never block the restore.
- Screen, activity and launcher notes as `InlineMessage`s of type Information or Warning.
  Later, "Fix it" opens the layout page for panels of missing screens.
- A warning above the action that panels are replaced and the Plasma shell restarts.
- "Restore" in the page's actions; one `PromptDialog` to confirm.

**Restore: running.** The page switches state, not a modal popup: a
`Kirigami.LoadingPlaceholder` with the current step and one determinate progress across
all steps, weighted by files. Optionally also a KJob-style entry in Plasma's job tracker,
as Kup does, since the desktop shell restarts in the middle.

**Restore: result.** What was restored, what was skipped and why, and what is left to do:
installers still running in their windows, store items to install, launchers without an
app. Actions: open the folder with the earlier versions, show the log.

**For KDE users, later.** A filter in the review list, the plan exported as text, and
item-level choice inside a category.

## Decisions

- Changed defaults need an explicit choice; nothing is preselected. Outside a move from
  Plasma 5 to 6 there should be few of them.
- A start page with two entries, "Save a backup" and "Restore a backup", instead of tabs:
  one rarely does both in one go. Each pushes its own flow on the page stack.

## Done in the second prototype

Start page; save page with the last backup and "Save…" as page action; restore as open →
review → running (in the page) → result; decisions inline per category with a counter;
store items split into "install from the backup" and "install from the KDE Store"; notes
as inline messages; missing launchers collapsed. Still open from the proposal: disclosure
per category on the save page, select all/none for store items, the job tracker entry,
and the layout page.
