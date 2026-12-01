"""The Quick Start Guide: one text, shown on the Quick start page of the app and printed by tools/make_quick_start_pdf.py.
Keep it short and in plain words. Nothing secret here: this repository is public."""
import os

TITLE = "WHO AFRO Administrative Data Operations Center"
SUBTITLE = ("Integrated platform to build, check, correct and publish the administrative (SIA) coverage data "
            "across the WHO African Region")

ABOUT = [
    "The Operations Center brings the whole life of the AFRO administrative data file into one place: the backup of the live file, "
    "the build of the next version (rules and corrections), the checks, the values, and the publication on SharePoint. "
    "It runs the same engine as the PC, so a build here and a build on a PC give the same file.",
    "Everything the app keeps lives in a SharePoint folder, so nothing depends on this server staying up. "
    "Only one job runs at a time.",
]

OBJECTIVES = [
    "Keep one trusted live file that every dashboard and report reads.",
    "Correct what can be corrected safely, and list the rest for the countries.",
    "Show what changed in each version, so nothing is published without being checked.",
    "Give each country its own list of records to check or correct.",
    "Keep SharePoint tidy: no old versions, no leftover big files.",
]

MOBILE = "Scan this QR code with the camera of your phone or tablet to open the live Operations Center."

# (heading, [paragraph (str) or list item (bold, text)])
SECTIONS = [
    ("The cycle in five steps (Cycle tab)", [
        ("1  Back up", "saves the file that is on SharePoint now as a new backup version (only if it changed). Everybody can do it."),
        ("2  Build", "refreshes the lookup from the GPEI API, starts from the live file, applies every rule and writes the new version, "
                     "the data dictionary, the audit, the quality report, the feedback workbook and the fix list."),
        ("3  Check", "compares the build with the file it started from: columns, rows, wrong-country Responses, duplicates, errors, "
                     "and every cell that changed. It stops the cycle on a real problem."),
        ("4  Store values", "writes the check_dp values into the file (no Excel needed)."),
        ("5  Publish", "replaces the data file and the data dictionary on SharePoint, backs up again, and cleans the SharePoint folder "
                       "as its last step. It stops if the live file changed since the build."),
        ("Run the whole cycle", "refreshes the scope if it is due (on the PC), inspects the submissions, then does the build, check, values and publish in one go and stops at the first problem."),
    ]),
    ("What the Build corrects for you", [
        ("Co-administration", "merges an nOPV2 and a bOPV record of the same district into one combined record."),
        ("Copy and drag-fill errors", "restores a Response of another country or a wrong nOPV label from the lookup and the backups."),
        ("Response", "fills an empty Response and renames a shortened one to the lookup's spelling."),
        ("Names", "standard country names (TANZANIA, CAMEROUN ...) and province spelling (MAI NDOMBE = MAINDOMBE, PROVINCIA DE NAMPULA = NAMPULA)."),
        ("Population", "corrects an impossible target population, and a target that is 10 or 100 times off when the reported coverage "
                       "and the district's other campaigns agree."),
        ("Coverage", "fills an empty CVPolio with vaccinated / target."),
        ("Hygiene", "removes stray characters, turns text dates into dates, removes exact duplicate records."),
        ("Only when the answer is unique", "otherwise the record is left as it is and listed. Every change is in the audit workbook."),
    ]),
    ("What it only flags: the fix list", [
        "Some problems have no safe answer: missing key fields, a report date before the SIA start, a target larger than the total "
        "population, coverage above the ceiling, a target very different from the other campaigns, a province to confirm, "
        "a record entered twice.",
        ("Fix list by country", "has one sheet per problem with the row, the column to correct, the current value and, when there is one, "
                                "a suggested value. In Files & feedback, choose a country and download its fix list to send to the focal point."),
    ]),
    ("Duplicates: check and fix", [
        "A record entered twice is the same Country, Province, District, date, round, vaccine and Response with the same population "
        "and results. Records with the same names but other figures are different units and are never treated as duplicates.",
        ("Find duplicates", "(Quality & compare) lists each group with the record a fix would keep and the one it would remove. It changes nothing."),
        ("Duplicates choice", "(Cycle tab) decides what Build does: flag only (default), or remove the extra copy and keep the most "
                              "complete or the first record. Removing asks for a confirmation."),
    ]),
    ("New submissions from the countries (Submissions tab)", [
        "The files the countries send are kept in the SharePoint folder Admin_data_submissions. The app only reads that folder: it never "
        "moves, renames or deletes a file there.",
        ("1  Inspect", "reads every file, says whether it is in the template format or which columns could be mapped with certainty "
                       "(otherwise the file is blocked with the reason), checks every record and value, and compares with the live file. "
                       "It corrects what has one safe answer (names, spelling, dates, numbers written as text, the country code, Year and month, "
                       "an empty Response from the lookup) and lists every correction in the report. "
                       "It also takes the campaign from the live file, the lookup or the file name when the file does not write it "
                       "(listed in the report sheet Decisions_needed, to confirm), corrects a year typed wrongly in a date, flags records of an "
                       "older campaign inside a file, a vaccine that differs from the lookup, coverage above the ceiling, new records that two "
                       "files both carry (sheet Overlap_between_files), and records that look like live records under another campaign name, "
                       "province name or date (possible duplicates, never added). Tally sheets, eTally files and call-in workbooks are read as "
                       "checks against the live file. Coverage above the ceiling is only listed (the live file has its own coverage columns), "
                       "duplicates are removed, new records get the lookup's campaign name, round and planned date, and a record that is the same "
                       "as a live one under another campaign name is matched, not added. Files that are clearly not admin data (IM, LQAS, AEFI, "
                       "supplies, summaries) are labelled NOT ADMIN DATA; admin data in another template is never ignored. Records that fail a "
                       "check are held back with their reason, never lost. The Held back sub-tab sorts them (same record, figures far apart, look at it) "
                       "and a person can close a group as a duplicate that is not added; the decision is kept. An inspection reads again only the "
                       "files that are new or changed since the last one."),
        ("Automatic rules", "four rules take what is safe without a decision: harmless findings only; findings the lookup confirms; the same "
                            "findings as a file a person accepted before; and the clean records of any file that is not in the wrong folder or "
                            "against the lookup's vaccine. A person's decision always wins."),
        ("Feedback and pending data", "every inspection also writes a summary, the list of pending admin data (a lookup round with no data in "
                                      "the live file 15 days after its start; its sheets Lookup_issues list the rounds the lookup cannot place, with a message for the lookup maintainers), and one workbook per country with what it has to correct, "
                                      "confirm or send (a French sheet for the francophone countries). Download them in the Submissions tab; "
                                      "sending them to the countries is a person's step."),
        ("2  Decide", "an operator accepts or rejects each file after reading the report. A blocked file cannot be accepted. The app remembers "
                      "the decisions: a file with the same name pattern as one decided before shows that decision, and a re-sent copy of a "
                      "rejected file with the same layout and number of rows is rejected again. Accepting a file whose campaign was not written in it "
                      "keeps that campaign for the next inspection."),
        ("3  Build", "adds the records of the accepted files that are not yet in the live file. A record that is already there is never "
                     "changed: when the figures differ it is only listed in the report for the country. The Check step shows how many were added."),
        "Every decision is kept in a ledger in the SharePoint folder of the app (who, when, note). A file that is changed or replaced "
        "must be inspected again.",
    ]),
    ("The tabs", [
        ("Home", "the live file, the newest build, the backups and who did what last; the Quick start guide opens at the bottom."),
        ("Cycle", "the whole work, in the order it is done, as four small tabs. Run: the Autopilot button that does everything (scope if due, inspect, build, check, publish, feedback) and lists what is left for a person, or the steps one by one. Submissions: inspect the files of the countries, read the report, accept or reject each file. Lookup & wiring: refresh the scope (on the PC, needs R), propose and adopt the lookup fixes, preview the corrections, close pending rounds. Files & feedback: the files of a build and the feedback or fix list of one country. Operators only, except the backup and the downloads."),
        ("Pending admin data", "the same list as the executive review: rounds of the scope that have started and whose districts do not all have admin data, as Due (started more than 14 days ago) or Not due, with the districts still missing, plus the rounds to check, the old rounds to confirm closed, the ones that arrived, by country, year, month or the last X months; a way to close a round that did not take place; and the feedback of the countries."),
        ("Live data", "the live file itself: every record in one table to scroll down and sideways (main columns, all columns or the ones you choose) with a search, a drill-down from country to province, district and records, and charts with filters (country, province, district, response, vaccine, round, year, month, last X months, share of districts reaching 95% or more); the whole file, a search result or the filtered records can be downloaded as csv or xlsx with every column."),
        ("Explore & quality", "Find records in the live file, a build or a backup by country, province, district, Response, round or date. Quality & compare: inspect a version, find duplicates, compare two versions column by column."),
        ("Rules & activity", "Rules: every rule the build applies, with its source and its switch. Activity: the log of every job: who, what, when, result."),
    ]),
    ("Good to know", [
        "One job at a time. If the app says a job is running, wait for it to finish. 'Release the lock' is only for a job that crashed or "
        "an app that was restarted; never use it while someone is really running a job.",
        "A build needs about 2.7 GB of memory. On the Posit Free plan (4 GB) it works when nobody else uses the server; if the app says "
        "there is not enough memory, build on the PC with 'python admin.py build'.",
        "The live file on SharePoint keeps no version history. The backups (every published version) are kept for you.",
        "Publish skips the upload only when the live file is identical to the build. If someone re-saved the live file in Excel, "
        "the file is replaced by the build (same data).",
    ]),
    ("Data sources", [
        "The live file AFRO_admin_data.xlsx and its data dictionary on SharePoint.",
        "The campaign lookup, refreshed from the GPEI API at the start of every build and inspect.",
        "The geography reference (country, province, district of the region) and the backups of the live file.",
    ]),
]

SUPPORT_TEXT = "For technical assistance or data questions, please contact the WHO AFRO GIS CENTRE Team:"
# comma-separated list; OPS_SUPPORT_EMAILS replaces it
SUPPORT_EMAILS = [e.strip() for e in os.environ.get("OPS_SUPPORT_EMAILS", "afrgodim@who.int,mwanzam@who.int,tourayk@who.int").split(",") if e.strip()]
PDF_NAME = "WHO_AFRO_Admin_Operations_Center_Quick_Start.pdf"
