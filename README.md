# University Tracker

A Windows desktop application for organizing university and graduate program applications. Keep your shortlist, admission requirements, deadlines, funding options, and application progress together in a blue-themed interface built with Python and PySide6.

Programs, attachments and document versions are stored in a local SQLite database. You can use the application without installing Microsoft Excel, and the Windows installer includes Python and the application's dependencies.

**Current version** 2.0.1

**Upgrading from v1.5.0?** Create a full backup in Data tools before upgrading. Version 2.0 opens your existing database directly. Sync starts off and requires a separate confirmation for each transfer.

**Upgrading from v1.4.0?** Keep a full backup before upgrading. The app opens the same SQLite database. Existing programs start without saved budgets, and their original funding fields stay intact.

**Upgrading from v1.3 or earlier?** Back up `universities.xlsx` and close the old app first. The first launch with no database imports your workbook from the same data folder. It leaves the workbook in place. Future saves go to SQLite.

## Features

### Insights and recommendations

Open **Insights** and filter by country, degree and intake. **Export CSV** writes all five sections for the current selection. Reports may contain private details such as eligibility gaps and document names.

- **Outcomes** groups programs by country, degree, intake, status or priority. Submitted counts Applied, Interview, Waitlisted, Accepted and Rejected. Offer rate divides accepted programs by accepted plus rejected programs. Document readiness counts checked Required Documents items across the selection. A dash indicates no denominator.
- **Workload** groups open deadlines and tasks by time remaining, including overdue and undated items. It excludes rejected and withdrawn programs, completed items and primary deadlines after submission.
- **Costs** shows the median full-program net cost, outstanding application fees and confirmed funding coverage separately for each currency. Coverage divides the sum of covered costs by total expenses, capping coverage at each program's cost. Programs without budgets are excluded.
- **Recommendations** highlights approaching deadlines, missing documents, expiring linked files, eligibility issues and funding gaps. Choose **Open selected** to work on a suggestion. **Dashboard → Next steps** opens this list directly. Items due within two days and overdue items come first. Recommendations use local rules and never change a record automatically.
- **Best matches** uses the saved eligibility profile and comparison weights. It considers programs that pass recorded checks, have no past recorded deadline and are still in preparation. A missing deadline still needs verification. Each row explains its score. Use **Compare** to inspect up to four leading matches. Scores describe fit within the current filter and cannot predict admission.

### Optional folder sync

Use **Data tools → Sync library** or **Settings → Manage folder sync**. Sync is manual. The active database stays local. You supply the private folder and any service that copies it between your devices.

1. On your first device choose an empty, private folder outside the tracker data folder. Review the two summaries and confirm **Publish local copy**. The tracker creates `UniversityTracker-sync.sqlite3`.
2. Wait for the file to finish transferring. On the second device choose the corresponding folder and confirm **Receive shared copy**.
3. Before switching devices, publish your changes and wait for the folder provider to finish. Use **Check for changes** on the other device and receive the latest copy. Avoid concurrent edits. A local file lock cannot coordinate separate offline copies.
4. If both libraries changed, review the listed program and document differences and decide which whole copy to keep. **Publish** replaces the shared library. **Receive** replaces the local one. The app does not merge individual records. The preview compares program fields, links and document version metadata. It does not compare attachment bytes. Back up both libraries separately if you need to preserve edits from both devices.

Sync includes programs, plans, budgets, deleted records, documents, links and all attachment versions. Profile scores, weights, theme, notification preferences and sync settings stay on each device. Each receive backs up an existing local database in the regular backup folder, even if automatic backups are off. Publishing over an existing shared copy saves it under **Previous copies** in the shared folder. These copies do not rotate automatically. Restore them via **Data tools → Choose backup**.

Shared databases and previous copies are unencrypted. Use only trusted private folders with adequate space. **Disconnect** forgets the folder and sync history on this device. It leaves all local and shared files in place.

### Dashboard

- See totals for tracked programs, applications in progress, accepted offers, and open deadlines and dated tasks within the next 14 days.
- Select a segment in the status chart, a stage in its legend, or a country bar to open matching applications. This clears other shortlist filters.
- Review overdue and upcoming deadlines in the dashboard's deadline center.
- Double-click a row to edit its program or planner item. Choose **Tasks** or press **Ctrl+T** to review tasks across all programs.

### Calendar, tasks and reminders

- Open **Calendar** and switch between Month, Week, Agenda and Tasks. Choose a day to see its entries. The dots indicate item types and the number shows how many match the current filters.
- Choose **Add item** or right-click a program in Applications or Board and choose **Add task or date**. Link a task, scholarship, document submission, interview, enrollment, deposit or other deadline to the program. Tasks can have no due date.
- Edit the primary application deadline from Calendar or the program form. Clear it in the form. Applied, accepted, rejected and withdrawn programs leave the application deadline list. Their separate tasks and milestones stay visible until completed or removed.
- Choose **Complete** to finish an item. Enable **Show completed** to find it and choose **Reopen**. Removing a planner item bypasses the program recycle bin.
- In **Settings → Calendar and document reminders**, enable desktop notifications and choose a default lead time (7 days initially). Choose **Custom** for an individual item, enter 0 for the due date only, or choose **Off**. When running, the app checks once a minute for newly due reminders and sends an alert on the due date. Notification delivery depends on Windows settings. Exiting the app stops notifications.
- **Export .ics** writes all open dated items, including program names, notes and configured reminders, regardless of the current view or filter. Import this one-time snapshot into another calendar for all-day events. Changes in the tracker require a fresh export.

### Application board

Drag a card between status columns to update the program. Press Escape to cancel a drag. You can also select a card and use **Move selected**, right-click it, or press Space. Double-click a card to edit its program. Use **Jump to stage** to reach a distant column. Cards show task progress. Programs with no status appear under **Not Started**.

### Application workspace

- Add, edit, duplicate, and move programs to the recycle bin.
- Select one or more rows and use the star to mark favorites or the pin to keep programs first within the current sort. The **Favorites** and **Pinned** filters work together.
- Press **Ctrl+K** to search all active programs and pages, even when the table is filtered. Use arrow keys and Enter to open a result.
- Drag headers to rearrange columns or resize them. Right-click a header to choose visible columns or reset the table. These preferences persist for Applications, Dashboard deadlines, Deadlines and Recycle bin.
- Search university names, programs, requirements, notes, and other saved details.
- Filter by country, degree level, application status, priority, and deadline range.
- Sort by university name, earliest deadline, priority, or most recently checked.
- Drag the divider beside the table to resize the scrollable preview, or choose **Hide preview**. The app remembers your choice.
- Select a program and choose **View details** to read all populated fields. Click section headings to collapse them. **Read more** jumps to the first shortened field or checklist in the preview.
- Update the status of multiple selected applications through the context menu.
- Open a saved university website or application portal from the app.

### Detailed program records

| Category | Information you can track |
| --- | --- |
| University | Country, city, university type, website, and international student information |
| Program | Degree level, program name, department, specialization, teaching language, duration, intake, and application deadline |
| Admission | GPA and scale, IELTS, TOEFL, GRE, prerequisites, required documents, recommendations, portfolio, and interview requirements |
| Funding | Tuition and application fees, currencies, scholarships, funding amounts, tuition waivers, assistantships, stipends, and living costs |
| Research and application | Research areas, potential supervisors, research fit, ranking, priority, application status, reminder notes, and last-checked date |

Choose application deadlines from the calendar picker, or clear the date when a deadline has not been announced.

### Long entries and checklists

Multiline fields grow from four to twelve lines, then scroll. Choose **Expand** above any of them to open a resizable editor with word and character counts, undo, redo, plain-text lists, and **Copy all**. Select several lines to format them together. In the editor and the read-only details window, use **A−** and **A+** to change the text size.

1. Open **Admission** in an application form and choose **Checklist** next to **Required Documents** or **Bachelor's Prerequisites**.
2. Type an item and press Enter, or choose **Add from text** to copy each distinct, nonempty line from the Text tab. The original description stays intact. Later edits to the description and checklist are independent.
3. Select an item to rename it or enter requirements and notes. Tick the checkbox to update the progress bar.
4. Choose **Apply** to return to the form, then **Save** to save the program to the database. **Cancel** in the expanded editor discards the changes made there.

### Documents

- Right-click a single program in **Applications** and choose **Manage documents**. Drop files into the page or choose **Add files**. Each file can be up to 50 MB. The tracker saves a copy, so later changes to the original stay separate.
- Choose **All programs** to see the shared library. Search by name or filename and filter by category. **Link** a file to multiple programs or to individual **Required Documents** checklist items. You decide when to mark each item ready.
- Choose **Edit details** to name a document, categorize it or set an expiry date. Expiry alerts use the default desktop notification lead time while the app is running. Document expiry dates are separate from the Calendar and its exports.
- Choose **New version** to retain earlier revisions. Select any version to **Preview** a PDF, common image or short text file, or **Save copy** to extract the original bytes.
- **Unlink** keeps the file in the library. Removing a checklist item leaves its file linked to the program. Purging a program removes its links. **Delete** in Documents immediately removes all versions and links for that document, bypassing the program recycle bin.

### Eligibility

Open **Eligibility → Edit profile** to enter your GPA and scale, IELTS, TOEFL and GRE scores. Enable international applicant checks if relevant. Leave unavailable scores blank. Select a program to see the recorded minimum and the reason for each result. Filter by **Checks passed**, **Gap found** or **Needs review**.

- A plain numeric minimum can be checked directly. GPA scales must match. The checker leaves missing scores, unclear scales, text such as section minimums and written prerequisites for manual review. Enter test scores and requirements on matching scales.
- When both IELTS and TOEFL are listed, enable the alternatives option only if the programs accept either test. This preference applies to all programs. Explicitly optional or waived tests are skipped.
- Results cover the recorded checks only. Verify official admission requirements, score validity, prerequisites and deadlines with the university.

### Financial planning

Open **Budget** and double-click a program, or select it in **Applications** and choose **Plan budget** from the right-click menu.

1. Choose a three-letter currency code and enter the program length in months. When possible the editor suggests numeric amounts from the program form. Check the amount and period before saving. Mixed currencies require manual entry in a common currency.
2. Enter tuition, living costs, application fees and other expenses. Enter zero for free tuition or housing. Other blank amounts count as zero. Paid fees stay in expenses. Waived fees are excluded. Unpaid fee totals are grouped by currency for the visible programs.
3. Add scholarship and stipend amounts once each. Set each award to **Confirmed** or **Pending**. Use **Include pending** to see what would change if pending awards came through.
4. Switch between **First year** (up to 12 months) and **Full program**. One-time items count once in both views. Annual amounts are prorated by month and each line is rounded to two decimal places. Net cost is expenses less included funding, with any surplus shown separately.
5. Filter by currency or search for programs. **Export CSV** writes the visible saved budgets using the selected period and funding scenario. No exchange rates are downloaded or applied.

Budgets are separate estimates. Changes to the program form do not update a saved budget. Use **Edit budget** to revise it. Duplicating a program starts a fresh estimate. Full backups include budgets, as do program exports in the **Budget Plan** JSON column. The budget report is a summary for review.

### Weighted comparison

Select up to four rows in **Compare** to see admission requirements, eligibility checks, full-program expenses, confirmed funding, net cost and research details. Choose **Weighted comparison** with two to four programs selected. Change the weights to see the ranking and each criterion’s point contribution update. **Save weights** remembers your preferences. **Reset weights** previews the defaults.

| Criterion | Default weight | How the app scores it |
| --- | ---: | --- |
| Research fit | 30 | Excellent to Poor scores 100, 75, 50, 25 or 0 |
| Net cost | 25 | Lowest confirmed net cost gets 100, highest gets 0, with linear interpolation. Ties at equal cost across the selection get 100. |
| Funding coverage | 20 | Confirmed funding as a percentage of expenses, capped at 100. Zero expenses give no coverage ratio. |
| Priority | 15 | High, Medium, Low and Backup score 100, 65, 30 and 0 |
| Document readiness | 10 | Percentage of checked items in Required Documents |

A weight of zero disables a criterion. If any selected program lacks a value, that criterion is excluded for everyone. Mixed currencies exclude net cost. Remaining weights are normalized to 100 points. A dash means the criterion or total could not be scored. Eligibility appears beside the results independently of the weighted score.

Applicant scores and comparison weights are saved in local workspace preferences. They stay outside database backups and spreadsheet exports. Use **Clear fields** and then **Save** in the profile editor to clear the stored scores.

### Settings and recovery

- Under **Settings → Appearance**, choose **Choose image…** to use a PNG, JPEG, WebP, BMP, ICO or SVG as the application icon. The preview, application window and tray update immediately. **Use default** restores the icon shipped with your build. A scaled copy is saved in local preferences, so moving the original image is safe.
- The v2.0.1 installer links the Start menu and optional desktop shortcuts to the changeable icon. Select **Create a desktop shortcut** during installation to replace an older shortcut. Windows can cache icons. If needed, refresh the desktop or unpin and re-pin an older taskbar shortcut. The EXE file itself retains the build icon.
- **Smooth scrolling** is on by default for mouse wheels in tables, lists, forms and long text. Hold **Shift** while scrolling to move horizontally. Turn it off in Appearance to use standard Qt wheel behavior.

- Choose **Light**, **Dark** or **System** in Settings. The button beside the UNI TRACKER logo collapses the sidebar to icons.
- **Recycle bin** retains deleted records, including notes, checklist progress, favorites and pins. Select records to restore or delete permanently. A record matching an active university, program and country stays in the bin until the conflict is resolved.
- **Automatic backups** keep the previous database in `Excel_Sheets/Backups` before each overwrite. All document versions are included, so allow enough free disk space. Choose **Every save** (default), **Once a day** (before the first overwrite that day) or **Off**. Retain 5, 10 (default), 20 or 50 automatic copies. Older automatic copies rotate after a successful backup and save.
- **Restore backup** replaces active and deleted records, attachments, links and version history. It backs up the current database first even if automatic backups are off. Existing backups may contain permanently deleted programs. Keep separate manual backups on another drive for protection against disk loss.

### Data tools

- **Import Excel or CSV** merges active rows. Choose whether to update matching records or skip them. This also works with previous Excel backups. The hidden recycle bin is only imported during initial migration.
- **Export Excel** groups programs by country and includes a hidden recycle bin if needed. **Export CSV** saves just the filtered shortlist. Both omit attached files and version history.
- **Create backup** saves a complete SQLite copy. Use **Choose backup** to restore it, including when moving to a new computer. This replaces the destination data. Settings such as theme and notification preferences stay local to each installation.
- **Open folder** shows the data folder. **Reload data** reads changes saved from another window. The tracker blocks stale saves to avoid overwriting newer changes.

## Install on Windows

The installer supports **Windows 10 version 1809 or newer and Windows 11**, on systems compatible with x64 applications.

1. Open this repository's **Releases** page and download `UniversityTracker-Setup-<version>.exe`.
2. Run the installer and choose the installation folder.
3. Optionally enable the desktop shortcut.
4. Launch **University Tracker** from the Start Menu or the installer's finish page.

Installation is for the current Windows user and does not require administrator rights. Python, Excel, and Inno Setup are not required on the recipient's computer.

New users start with an empty tracker. The installer excludes personal databases, workbooks and attachments.

## Run from source

You need Python 3.11 or newer. From the project folder, run these commands in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements_qt.txt
.\.venv\Scripts\python.exe university_tracker_qt.py
```

The requirements file includes PySide6, openpyxl, and PyInstaller. The commands above use the virtual environment directly, so activating it is optional.

## First steps

1. Click **Add program** and enter the required **Country**, **University**, and **Program Name** fields.
2. Fill in the admission, funding, and research details you have collected, then save the record.
3. Use **Applications** to search, filter, and update your shortlist.
4. Open **Board** to change stages or **Calendar** to track tasks and deadlines.
5. Review **Eligibility** and **Budget**, then use **Compare** to evaluate up to four programs together.
6. Open **Documents** to attach files. Keep a separate full backup from **Data tools**.

## Data storage

| How you run the app | Database location |
| --- | --- |
| Installed Windows app | `%LOCALAPPDATA%\University Tracker\Excel_Sheets\universities.sqlite3` |
| Portable executable | `Excel_Sheets\universities.sqlite3` beside `UniversityTrackerQt.exe` |
| Python source | `Excel_Sheets\universities.sqlite3` in the project folder |

Use **Data tools → Open folder** to find your data. The folder keeps its historical name for compatibility. The installed app preserves personal data on upgrade and uninstall.

The tracker creates the database on the first save or during migration. Initial migration includes the hidden recycle bin, planner entries, checklist data, favorites and pins. If validation fails, correct a copy of the workbook before retrying. After migration the workbook no longer syncs with the app. Earlier Excel backups stay on disk separately from SQLite backups.

The database and its backups contain unencrypted copies of your documents. Store them privately. Avoid sharing the data folder with anyone who should not see your records. See the [quick-start guide](installer/QUICK_START.txt) for moving to another computer.

For spreadsheet compatibility, each field and each serialized checklist or planner list is still limited to 32,767 characters. Use the app to edit the **Document Checklist**, **Prerequisite Checklist** and **Planner Items** JSON columns. Checklist items linked to files include an identifier that keeps links intact when you rename the item. Duplicating a program starts it without planner items or file links.

## CSV import and export

An import file must contain these exact column headers and a value for each of them in every program you want to import:

```csv
Country,University,Program Name
Italy,Example University,MSc Computer Science
```

Other supported fields can be included using the same names as the application's workbook headers. For example:

```csv
Country,University,Program Name,Degree Level,Application Status,Application Deadline,Priority
Italy,Example University,MSc Computer Science,Master's,Researching,2027-02-15,High
```

Use `YYYY-MM-DD` for deadline dates. During import, you can choose to update or skip existing records with the same university, program name and country. Updates preserve columns omitted from the CSV. A blank cell in an included column clears its previous value. Exporting writes all supported fields, including checklist data, for the applications currently included by your filters.

## Keyboard shortcuts

| Shortcut | Action |
| --- | --- |
| `Ctrl+K` | Search all active programs and pages |
| `Ctrl+T` | Open the Tasks view in Calendar |
| `Ctrl+,` | Open Settings |
| `Ctrl+N` | Add a program |
| `Ctrl+F` | Search applications, or find text in the expanded editor or reader |
| `F3` / `Shift+F3` | Find next or previous match in the editor or reader |
| `F11` | Toggle full screen in the editor or reader |
| `Ctrl+I` | Import programs from Excel or CSV |
| `Ctrl+E` | Export the filtered shortlist to CSV |
| `Ctrl+D` | Duplicate a selected program |
| `Delete` | Move selected rows to the recycle bin when the Applications table has focus |

## Build the Windows application

Build on Windows using 64-bit Python 3.11 or newer.

Both builders use the blue graduation cap by default. To embed your own image in a build, pass it explicitly. A square image of at least 256 × 256 pixels works best. Personal choices in Settings stay out of builds.

```powershell
.\build_university_tracker_qt.bat "C:\Images\my icon.png"
.\build_university_tracker_installer.bat --icon "C:\Images\my icon.png"
```

### Portable executable

```powershell
.\build_university_tracker_qt.bat
```

The executable is created at:

```text
dist_qt/UniversityTrackerQt.exe
```

The portable builder leaves personal files in place. Distribute only the executable. For an upgrade, place it beside your existing `Excel_Sheets` folder.

### Windows installer

```powershell
.\build_university_tracker_installer.bat
```

The builder packages the app and its dependencies, then compiles an Inno Setup installer. If no compiler is available, it downloads a pinned official version, verifies its SHA-256 checksum, and prepares it in portable mode inside `.installer-tools`.

The output files are:

```text
dist_installer/UniversityTracker-Setup-<version>.exe
dist_installer/UniversityTracker-Setup-<version>.exe.sha256
```

For an offline build, install the Python requirements and provide an existing Inno Setup compiler:

```powershell
.\build_university_tracker_installer.bat --skip-dependencies --compiler "C:\path\to\ISCC.exe"
```

For a new release, update `APP_VERSION` in `university_tracker_qt.py` and the fallback version in `installer/university_tracker.iss`, then rebuild. Keep the installer `AppId` unchanged so upgrades find the existing installation. Dependency license files are included in the installed application's `ThirdPartyLicenses` folder.

Publish the setup executable and its checksum as GitHub Release assets. Keep generated build folders, downloaded compiler files, caches, and personal workbooks out of the source repository.

## Project structure

```text
university_tracker_qt.py                  Main Qt application and spreadsheet exchange
tracker_budget.py                         Budget validation, costs and funding projections
tracker_budget_ui.py                      Budget editor, shortlist costs and CSV report
tracker_decision.py                       Eligibility rules and weighted scoring
tracker_decision_ui.py                    Applicant profile, eligibility and comparison views
tracker_icons.py                          Multi-size Windows icon generation and shortcut updates
tracker_scrolling.py                      Smooth wheel scrolling and nested view handling
tracker_insights.py                       Analytics, workload and recommendation rules
tracker_insights_ui.py                    Insights filters, charts, reports and actions
tracker_sync.py                           Shared folder transfers and conflict checks
tracker_sync_ui.py                        Sync preview and confirmation dialog
tracker_storage.py                        SQLite transactions, migration, backups and document storage
tracker_documents.py                      Shared document library, previews and expiry alerts
tracker_details.py                        Expanded editor, checklists, and reader
tracker_workspace.py                      Icons, charts, global search, themes, and table preferences
tracker_planner.py                        Calendar, task editor, and application board
tracker_schedule.py                       Planner storage, reminder timing, and iCalendar export
requirements_qt.txt                      Python dependencies
build_university_tracker_qt.bat           Portable executable builder
build_university_tracker_installer.bat    Windows installer builder
installer/
    build_installer.py                   Packaging and compiler orchestration
    university_tracker.iss               Installer configuration
    installed-mode.txt                   Enables per-user storage in installed copies
    QUICK_START.txt                      Installed application guide
tests/
    test_installer_storage.py            Source, portable, and installed storage checks
    test_experience.py                   Two-device sync, analytics and recommendation checks
    test_decisions.py                    Budget, eligibility, scoring and upgrade workflows
    test_documents.py                    Migration, recovery, links, versions and PDF preview
    test_long_text.py                    Editing, reading, and workbook compatibility checks
    test_workspace.py                    Workspace preferences, search, backups, and recovery
    test_planner.py                      Calendar, reminders, export, and board interactions
```

## Tests

With the Python dependencies installed, run:

```powershell
python -m unittest discover -s tests -v
```

These tests use temporary databases, workbooks and offscreen Qt windows. They cover storage locations, editing and canceling drafts, checklist persistence, reading mode, preview settings, import compatibility, oversized entries, chart filtering, global search, saved preferences, recovery, calendar editing, reminders, export and board moves.
