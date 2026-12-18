# Introduction to TaskDash

## Introduction

TaskDash watches the scheduled tasks on one Windows computer. It runs every hour, reads the Task
Scheduler, and publishes what it finds to ArcGIS Online. A dashboard shows the result.

Use TaskDash to answer these questions:

- Which tasks failed, never ran, are disabled or are stuck?
- Which tasks are overdue?
- Which tasks changed recently, for example a new task, a removed task or a task that started to fail?
- What did each task's log files report, such as records processed or error lines?

TaskDash reads three sources on the computer:

- The task definitions and their last result.
- The run history in the Windows event log `Microsoft-Windows-TaskScheduler/Operational`.
- The log files of each task, which TaskDash mines for counts, durations and error lines.

It writes the rows to six hosted tables. It never changes a task. A read-only view of those
tables feeds the dashboard. If you turn on e-mail alerts, TaskDash sends an e-mail when a task fails
or is overdue, and when it recovers. It can also send one daily check e-mail.

TaskDash protects what it publishes. By default, it hides command lines, account names, paths and
log samples. It also removes secrets from the free text that it publishes. See [SECURITY.md](../SECURITY.md).

### Words in this guide

- **Task:** a scheduled task in Windows Task Scheduler. TaskDash watches tasks.
- **Computer:** the Windows computer whose tasks TaskDash reads. The dashboard shows its name in the
  **Host** column.
- **Collector:** the run of `taskdash collect --apply` that the hourly scheduled task starts. It
  reads the tasks and publishes the rows.
- **Service and view:** the service is the hosted feature layer that holds the six tables. The view
  is a read-only layer on the service. The dashboard reads the view.
- **Heartbeat:** the time since the collector last saved data. The dashboard shows it as a tile.
- **Setting note:** a risk in the setup of a task, such as catch-up turned off. It is not a failure.
- **Metric:** a named number that a task's script writes to its log, such as a record count.
- **Workflow:** the script or program that a task runs. TaskDash uses this word only in the file
  name `workflow_descriptions.json` and in the **Workflow Metrics** tab. That tab shows the metrics.

## Deploy the solution

Follow [INSTALL.md](INSTALL.md). It takes you from nothing to a working dashboard in about one
hour. The guide covers the install and the ArcGIS sign-in. It then covers the creation of the
ArcGIS items, the hourly task and the check of the first run.

After the install, use these guides:

- [CONFIGURE.md](CONFIGURE.md) describes every setting.
- [USE.md](USE.md) shows how to read the dashboard and the alert e-mails.
- [UPGRADE.md](UPGRADE.md) moves an install to a new release, or back to the previous one.
- [ROTATE.md](ROTATE.md) changes the ArcGIS, mail or task account password.
- [APPROVAL.md](APPROVAL.md) is a one-page sheet for your IT and security review.
- [TROUBLESHOOTING.md](TROUBLESHOOTING.md) lists each error message and its fix.

## Requirements

### ArcGIS Online

- **Account that installs and runs TaskDash:** a built-in ArcGIS account with a user name and a
  password. Multifactor authentication must be off for it. An account that signs in only through
  single sign-on (SAML) cannot be used.
- **User type:** Creator. A Creator has the privileges that TaskDash needs. For a production install,
  use a dedicated account with a custom role that holds only these privileges. `taskdash preflight`
  checks them:
  - create items;
  - publish hosted feature layers;
  - create groups;
  - share items to groups;
  - edit features.
- **Sharing:** `taskdash setup` shares only the view and the dashboard, and only with its own
  private group. TaskDash never shares anything with everyone.
- **Internet access** from the computer over HTTPS to `www.arcgis.com`, your organization's
  `<org>.maps.arcgis.com` and `*.arcgis.com`. A proxy is possible. INSTALL.md shows how to set it.

ArcGIS Enterprise is not tested yet.

### External components

The computer that runs TaskDash needs these components:

- **Windows:** Windows 10, Windows 11 or Windows Server 2016 or later.
- **PowerShell:** Windows PowerShell (`powershell.exe`). TaskDash calls it to read the Task
  Scheduler, and the task installer is a PowerShell script.
- **Python:** 64-bit Python 3.13 from python.org, installed for all users. This is the supported
  version. The package installs on 3.11 and 3.12, and CI tests both, but they are not supported.
- **The `arcgis` package:** version 2.4 or later and earlier than 3. The wheel installs it.
- **The `pywin32` and `keyring` packages:** the wheel installs `pywin32`. The `arcgis` package installs
  `keyring`, and the `smtp` extra in the install guide's `pip install` line names it too.
  TaskDash reads `keyring` only if you set a mail user name. The mail password comes from the Windows keyring.
- **A Windows account for the task:** a member of the local Administrators group, with a password.
  A standard account sees only some of the tasks.
- **ArcGIS Pro:** TaskDash does not need it. Install it only where the tasks you monitor run arcpy.
  If it is there, you can install TaskDash into a clone of Pro's Python environment. INSTALL.md
  shows how.

### Tested scale

TaskDash is tested on one computer with 29 tasks that run at most hourly. A weekly automated test
also runs the offline passes on 500 synthetic tasks and checks that they finish in 15 minutes.
Larger installs may work.
Your computer can monitor more tasks, or tasks that repeat more often than hourly. Then the message
on the `tested scale` line of `taskdash preflight` starts with `WARNING`. That line is not a failure.

## Information products

TaskDash creates these items in your ArcGIS Online organization. `taskdash setup --apply` puts the
items in one folder, named `TaskDash` by default. The group is not in the folder.

| Name | Item type | Minimum user type | Shared with |
|---|---|---|---|
| TaskDash (dashboard) | Dashboard | Viewer, not tested; Creator to create it | The viewers group |
| TaskDash (service) | Hosted feature layer with six tables | Creator | Nobody (owner only) |
| TaskInventory | Table in the service | Creator | Nobody (owner only) |
| TaskRuns | Table in the service | Creator | Nobody (owner only) |
| TaskMetrics | Table in the service | Creator | Nobody (owner only) |
| CollectorRuns | Table in the service | Creator | Nobody (owner only) |
| TaskChanges | Table in the service | Creator | Nobody (owner only) |
| MetricChange | Table in the service | Creator | Nobody (owner only) |
| TaskDash_view | Hosted feature layer view, query only | Viewer, not tested; Creator to create it | The viewers group |
| TaskDash viewers | Group, private, by invitation | Viewer, not tested; Creator to create it | Not applicable |
| Alert e-mail | E-mail, not an ArcGIS item | None | The addresses in `alerting.to` |

The dashboard reads the view, not the service. The view cannot edit data, and it hides the fields
that your privacy settings hide. Members of the viewers group can open the dashboard and read the
view. The names above are the defaults. The `--title-prefix`, `--folder` and `--group-title`
options of `taskdash setup` change them.

What each table holds:

| Table | One row per | Kept for |
|---|---|---|
| TaskInventory | scheduled task, with its current state and last-run outcome | While the task exists |
| TaskRuns | task run, taken from the Task Scheduler event log | 90 days |
| TaskMetrics | metric value mined from a task's log files | 90 days |
| CollectorRuns | run of the TaskDash collector, with its timing, counts and outcome | 90 days |
| TaskChanges | detected change in a task's state | 365 days |
| MetricChange | metric series, with its latest value and its usual value; the dashboard's Metric Change reads it | 90 days |

These periods are the defaults of `retention.runs_days` (TaskRuns and CollectorRuns),
`retention.metrics_days` (TaskMetrics and MetricChange) and `retention.changes_days`. TaskDash
removes older rows. It also removes an inventory row when its task is gone.

The alert e-mail is off by default. It needs `alerting.enabled` set to `true`, at least one address
in `alerting.to`, and a mail server in the `smtp` section of the config. It names the computer, the
failed and overdue tasks, and the other tasks that need attention. When several tasks fail for one
reason, it names the likely shared cause. It quotes up to the last 15 lines of a failed task's log, at most about 2 KB.
It also links to the dashboard. Set `alerting.include_log_tail` to `false` to leave the lines out. It removes secrets from the log lines it quotes. The daily check e-mail is
sent only when `alerting.heartbeat_hour` is set. The example config sets it to 7.

## Release notes

### 1.2.3 (2026-12-18)

Fixes and safer releases. A `<` in a task's actions no longer fails every run. A missed start shows
a Warning only when the missed-run count rises, and the Warning clears after 24 hours. An
unreachable network path, an odd log date or a long metric name no longer stops the hourly run. The
heartbeat tile works with more than one computer. Each release is now checked as a draft before it
goes public. See [CHANGELOG.md](../CHANGELOG.md).

### 1.2.0 (2026-11-23)

Easier install and upkeep, and less work per hourly run. `Install-TaskDash.ps1` installs in one
window, and `taskdash signin` and `taskdash preflight --as-task` set up and check the task account.
New commands remove the items that setup made, retire a computer that you took out of service,
and prune old local backup and log files. The hourly run
reads 30 days of runs, sends only changed metric files, and Metric Change reads a small new table.
Rules files can read comma decimals. `Install-TaskDash.ps1 -Upgrade` does an upgrade in order, and
preflight stops on an unsafe install folder or a mail password sent without encryption. Before you
upgrade, note that Python 3.13 is the supported version. See [UPGRADE.md](UPGRADE.md) and
[CHANGELOG.md](../CHANGELOG.md).

### 1.1.0 (2026-10-27)

TaskDash no longer fails silently: a failed alert e-mail, a turned-off or
wrapped Task Scheduler log, an unreadable task and a slow first run each show in the run result. A
new `taskdash test-alert` command checks the e-mail path. Secret scrubbing covers more forms and
TaskDash's own log. `metrics.log_roots` can confine log reads. Each release carries Sigstore
signatures, a hash-pinned lock file and an SBOM. Before you upgrade, note that the default
collector task name is now `TaskDash Collector`; set `scheduler.collector_task_name` if your task
has another name. See [CHANGELOG.md](../CHANGELOG.md).

### 1.0.2 (2026-10-19)

Paged reads from the hosted tables are ordered by object ID. This keeps certificate checks on for
the whole run with the Python that ships with ArcGIS Pro 3.6 and 3.7. See
[CHANGELOG.md](../CHANGELOG.md).

### 1.0.1 (2026-10-18)

Fixes from the release audit. Setup keeps the view in the setup folder and lists a half-made view
for the undo. The demo explains that it signs in only through a profile. The release checksum file
works with `sha256sum -c`. See [CHANGELOG.md](../CHANGELOG.md) for the full list.

### 1.0.0 (2026-10-18)

The first stable version.

- Collects the task definitions, the run history and the log metrics of one Windows computer.
  Publishes them every hour to five hosted tables.
- Shows the result on a dashboard that reads a query-only view. The service stays owner only.
- Creates every ArcGIS item with one command, `taskdash setup --apply`, and checks the computer
  and the account with `taskdash preflight`.
- Installs as a Python wheel, with an installer script that registers the hourly task.
- Sends alert e-mails when a task fails or is overdue. One e-mail names a likely shared cause when
  several tasks fail for one reason. An optional daily check e-mail reports the state of all tasks.
- Pings an outside health-check address at the start and the end of each hourly run, if you
  configure one. A failed run pings the address with `/fail` added.
- Hides command lines, account names, paths and log samples from viewers by default.
- Removes secrets from the free-text fields it publishes and from alert e-mails.
- Keeps the ArcGIS password in a saved sign-in profile and the mail password in the Windows
  keyring. It stores neither in the config.
- Writes nothing to ArcGIS Online and sends no e-mail unless you pass `--apply`. Without it, a
  command only checks and reports.

See [CHANGELOG.md](../CHANGELOG.md) for the full history.

## Known limits

- One computer per install. Several computers can publish to one service, because every row holds
  the computer name. See "Add another computer" in [INSTALL.md](INSTALL.md).
- The dashboard shows run times in the time zone of the viewer's device. The schedules use the
  clock of the computer that runs the tasks.
- TaskDash is tested on ArcGIS Online only. ArcGIS Enterprise is not tested yet.
- Scrubbing secrets from command lines and log samples is best effort. A secret in an unusual form
  may pass. Keep the privacy switches on.
- TaskDash is tested on one computer with 29 tasks that run at most hourly. A weekly automated
  test also runs the offline passes on 500 synthetic tasks.
- TaskDash must run on the computer it watches. It cannot read another computer's tasks.
- The install must run at the computer's console or through Remote Desktop. A PowerShell remoting
  session cannot read the saved sign-in.
- The task account must be an administrator on the computer.
- The ArcGIS account must be a built-in account without multifactor authentication.
- Run history starts at the moment the Task Scheduler event log is turned on. On a busy log, the
  first run keeps only the newest `history.first_run_max_events` events, so it can start later.
  "Keep more or less history" in `docs/CONFIGURE.md` explains how to read more.

## Questions and answers

### Why does a task show Warning?

Task Scheduler reported a rise in the missed-run count or a warning result code for the task. A task with no next run
time, when its schedule needs one, also shows Warning. No run failed, so the task counts under
**Other warnings**, not **Failed (last run)**. Open the task in the **Task health** table and read its
`Why` text. See "2. Read the tiles" in [USE.md](USE.md#2-read-the-tiles).

### Why does the dashboard not show new data?

The collector saves data once an hour, and most widgets change only when you reload the page. Reload
the page first. Then read the **Collector heartbeat** tile. If it shows **Late** or **Down**, the
collector stopped, and every other number is old. See "1. Check that the data is current" in
[USE.md](USE.md#1-check-that-the-data-is-current) and "6. Check the collector itself" in
[USE.md](USE.md#6-check-the-collector-itself).

### How do I add another computer?

Do not run `taskdash setup` on it. Do steps 1, 3, 4 and 5 of the install. Copy the config of the
first computer, set `host_name_override` to `""` and give it its own health-check address. Then
register the task and run it once. The new computer shows in the **Host** filter. See "Add another
computer" in [INSTALL.md](INSTALL.md#add-another-computer).

### What data leaves the computer?

TaskDash sends task names, task descriptions, computer names, schedules, run results, metric numbers and short error text to your
ArcGIS Online organization. By default, it hides command lines, account names, paths and log
samples, and it removes secrets from the free text. If you turn on alerts, it also sends e-mail
through your mail server. If you set `alerting.healthcheck_url`, it pings that address and sends no
data. TaskDash has no update check and no telemetry. See "Privacy switches" in
[CONFIGURE.md](CONFIGURE.md#privacy-switches) and "Endpoints it contacts" in [APPROVAL.md](APPROVAL.md).

### How do I mute a task?

Add an entry to `alerting.maintenance_windows`. A window with a start and an end time holds the
alerts for a planned job. An entry with `"end": null` mutes the task until you delete the entry.
The task still shows on the dashboard, and its `Why` text says it is muted. See "Mute one task
until you remove the entry" in [CONFIGURE.md](CONFIGURE.md#mute-one-task-until-you-remove-the-entry).

### How do I upgrade?

Download the new release files, then run the installer with `-Upgrade`. Run it first without
`-Apply` to check the change. If the new release fails, you can roll back. See "Upgrade" and
"Roll back" in [UPGRADE.md](UPGRADE.md#upgrade).

### What does Workflow Metrics mean?

The **Workflow Metrics** tab charts the numbers that your task scripts write to their log files, such
as records processed or run time. A task can end with no error and still process less data than
usual. The tab shows that. To make a script report a number, print a line that starts with
`TASKDASH` and holds `key=value` pairs. See "Write a metric line" in
[CONFIGURE.md](CONFIGURE.md#write-a-metric-line) and the tab in [USE.md](USE.md#part-2-reliability-over-time-for-the-manager).

### How long does TaskDash keep the history?

By default, it keeps 90 days of runs and of metrics, and 365 days of changes. Use the
`retention` keys to change this. See "Keep more or less history" in
[CONFIGURE.md](CONFIGURE.md#keep-more-or-less-history).

### Who can see the dashboard?

Setup shares the dashboard only with the viewers group. Its default title is `<prefix>TaskDash
viewers`, and `--group-title` sets another title. The owner of the items can also see it. Each viewer signs in to ArcGIS Online first. The code refuses to share any item with everyone. See "Give people access" in
[CONFIGURE.md](CONFIGURE.md#give-people-access).

### Does TaskDash change my tasks?

No. It never changes your other tasks. It reads the Task Scheduler, the event log and the log files.
The install registers one task of its own, `TaskDash Collector`. The command `taskdash preflight
--as-task --apply` also registers a temporary task and removes it again. The `--enable-event-log --apply`
switch of `taskdash preflight` turns on the Task Scheduler event log. TaskDash also writes to ArcGIS
Online and to its own folder. Without `--apply`, a command writes nothing to ArcGIS Online.

### How do I report a bug?

Open an issue in the public repository. Give the version from `taskdash --version`, the steps that
show the problem and the failing line from `taskdash status` or `taskdash preflight`. First remove
host names, account names and paths. Report a vulnerability through [SECURITY.md](../SECURITY.md),
not as an issue. Look up an error message in [TROUBLESHOOTING.md](TROUBLESHOOTING.md) first.
