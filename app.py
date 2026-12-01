"""AFRO Administrative Data Operations Center - Shiny for Python app (deployed from GitHub to Posit Connect Cloud)."""
import asyncio
import io
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pandas as pd
from shiny import App, reactive, render, ui

from opscenter import __version__, accept_preview, auth, config, explore, followup, guide, heldclose, livedata, overview, pipelines, provenance, scope_refresh, status, submissions_view, wiring_view
from opscenter.jobs import JobManager
from opscenter.store import Store, StoreError
from opscenter.workspace import Workspace

MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]

# ------------------------------------------------------------------------------------------------ shared objects
_store = None
_ws = None


def get_store():
    global _store
    if _store is None:
        _store = Store()
    return _store


def get_ws(store=None):
    global _ws
    if _ws is None:
        _ws = Workspace(store or get_store())
    _ws.store = store or get_store()
    return _ws


JM = JobManager(get_store, get_ws)

CSS = """
:root { --who:#009ADE; --ink:#1d2b36; --mut:#5f6f7c; --line:#dde5ea; --bg:#f5f8fa; }
body { background: var(--bg); color: var(--ink); }
.ops-head { display:flex; justify-content:space-between; align-items:center; padding:14px 0 6px; }
.ops-head h2 { margin:0; font-size:1.35rem; font-weight:650; }
.ops-head .sub { color:var(--mut); font-size:.88rem; }
.tile { background:#fff; border:1px solid var(--line); border-radius:10px; padding:14px 16px; height:100%; }
.tile .k { color:var(--mut); font-size:.78rem; text-transform:uppercase; letter-spacing:.04em; }
.tile .v { font-size:1.15rem; font-weight:650; margin-top:2px; word-break:break-word; }
.tile .s { color:var(--mut); font-size:.85rem; margin-top:2px; }
.stepcard { background:#fff; border:1px solid var(--line); border-radius:10px; padding:14px 16px; margin-bottom:10px; }
.stepcard h5 { margin:0 0 4px; font-size:1rem; }
.stepcard p { margin:0 0 10px; color:var(--mut); font-size:.88rem; }
.pill { display:inline-block; padding:2px 10px; border-radius:99px; font-size:.8rem; font-weight:600; background:#e8f4fb; color:#046; }
.pill.ok { background:#e3f5e8; color:#145a2a; } .pill.bad { background:#fde8e8; color:#8a1c1c; } .pill.wait { background:#fff3d6; color:#7a5400; }
pre.console, .consolewrap pre { background:#0f1b24; color:#d6e4ee; padding:12px 14px; border-radius:8px; max-height:420px; overflow:auto; font-size:.8rem; white-space:pre-wrap; }
.btn-who { background:var(--who); border-color:var(--who); color:#fff; }
.btn-who:hover { background:#0083bd; color:#fff; }
.note { color:var(--mut); font-size:.85rem; }
.chart { background:#fff; border:1px solid var(--line); border-radius:10px; padding:8px 10px; margin:4px 0 14px; }
.chart svg text { font-size:12px; fill:var(--ink); }
.chart .bar:hover .m { opacity:.75; }
.nav-tabs .nav-link.active { border-top:3px solid var(--who); font-weight:600; }
.guide-card { background:#fff; border:1px solid var(--line); border-radius:12px; padding:18px 22px; margin-bottom:14px; }
.guide-head { display:flex; justify-content:space-between; align-items:center; gap:16px; flex-wrap:wrap; background:linear-gradient(135deg,#f3f8fc,#e9f1f8); }
.guide-head h3 { margin:8px 0 4px; font-weight:700; color:#0b3a5a; }
.guide-head p { margin:0; max-width:640px; }
.guide-card h4 { font-size:1.05rem; font-weight:700; color:#0b3a5a; border-bottom:1px solid var(--line); padding-bottom:6px; margin:0 0 10px; }
.guide-card ul { margin:0 0 8px; padding-left:20px; } .guide-card li { margin-bottom:5px; }
.guide-qr { display:flex; gap:22px; align-items:center; flex-wrap:wrap; }
.guide-qr img.qr { width:170px; height:170px; border:2px solid var(--line); border-radius:10px; padding:6px; background:#fff; }
"""

app_ui = ui.page_fluid(
    ui.head_content(ui.tags.title("Administrative Data Operations Center"), ui.tags.style(CSS)),
    ui.div(ui.output_ui("main"), style="max-width:1280px;margin:0 auto;padding:0 12px 40px;"),
    title="Administrative Data Operations Center",
)


def pill(text, kind=""):
    return ui.span(text, class_="pill " + kind)


def tile(k, v, s=""):
    return ui.div(ui.div(k, class_="k"), ui.div(v, class_="v"), ui.div(s, class_="s"), class_="tile")


def login_view():
    miss = config.missing_settings()
    if miss:
        return ui.div(ui.h3("Operations Center - set-up needed"),
                      ui.p("These variables are not set (Posit Connect Cloud: content settings > Variables):"),
                      ui.tags.ul(*[ui.tags.li(ui.code(m)) for m in miss]), style="max-width:560px;margin:80px auto;")
    return ui.div(
        ui.h2("Administrative Data Operations Center"),
        ui.p("WHO AFRO GIS Centre. Sign in with your name and your key.", class_="note"),
        ui.input_text("u_name", "User"),
        ui.input_password("u_key", "Key"),
        ui.input_action_button("do_login", "Sign in", class_="btn-who"),
        ui.output_text("login_msg"),
        style="max-width:380px;margin:90px auto;background:#fff;border:1px solid var(--line);border-radius:12px;padding:26px;",
    )


# ------------------------------------------------------------------------------------------------ server
def server(input, output, session):
    user = reactive.value(None)
    msg = reactive.value("")
    ov = reactive.value(None)
    last_find = reactive.value(None)
    rules_text = reactive.value("")
    subs = reactive.value(None)
    wiring = reactive.value(None)

    # ---------------------------------------------------------------- login
    @render.text
    def login_msg():
        return msg()

    @reactive.effect
    @reactive.event(input.do_login)
    def _login():
        u, m = auth.login(input.u_name(), input.u_key())
        msg.set(m)
        if u:
            user.set(u)
            ov_task()
            rules_task()
            subs_task()
            wiring_task()

    @reactive.effect
    def _auto_login():
        """On a PC without OPS_USERS (Positron / run_local.py): the person at the keyboard is the operator, no sign-in page."""
        if config.LOCAL_LOGIN and user() is None:
            with reactive.isolate():
                user.set(dict(config.LOCAL_USER))
                ov_task()
                rules_task()
                subs_task()
                wiring_task()

    @reactive.effect
    @reactive.event(input.logout)
    def _logout():
        user.set(None)
        ov.set(None)

    # ---------------------------------------------------------------- background loads
    @reactive.extended_task
    async def ov_task():
        def work():
            store = get_store()
            return overview.load(store, get_ws(store))
        return await asyncio.to_thread(work)

    @reactive.effect
    def _ov_done():
        if ov_task.status() == "success":
            ov.set(ov_task.result())
            d = ov()
            ws = get_ws()
            try:
                src = explore.sources(ws)
                ch = {v: l for v, l in src}
                for i in ("x_source", "q_source", "d_source", "q_a", "q_b", "lv_source"):
                    ui.update_select(i, choices=ch, selected=list(ch)[0] if i != "q_b" else (list(ch)[1] if len(ch) > 1 else list(ch)[0]))
                ui.update_select("f_run", choices=[r["version"] for r in d["runs"]] or [""])
            except Exception:
                pass
        elif ov_task.status() == "error":
            if JM.busy() or isinstance(ov_task.error(), PermissionError):
                ui.notification_show("A file was in use while a job was running: the overview refreshes when the job ends.", duration=6)
            else:
                ui.notification_show("Could not read SharePoint: %s" % ov_task.error(), type="error", duration=12)

    @reactive.extended_task
    async def rules_task():
        def work():
            ws = get_ws()
            ws.prepare()
            p = subprocess.run([sys.executable, str(ws.engine / "admin.py"), "rules"], cwd=str(ws.engine), env=ws.env(),
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
            if p.returncode and not p.stdout:
                return "The rules could not be read (admin.py rules stopped, exit %s):\n%s" % (p.returncode, (p.stderr or "")[-1500:])
            return p.stdout or p.stderr or "admin.py rules printed nothing."
        return await asyncio.to_thread(work)

    @reactive.effect
    def _rules_done():
        if rules_task.status() == "success":
            rules_text.set(rules_task.result())
        elif rules_task.status() == "error":
            rules_text.set("The rules could not be read: %s: %s\nPress Refresh to try again." % (type(rules_task.error()).__name__, rules_task.error()))

    @reactive.extended_task
    async def subs_task():
        def work():
            store = get_store()
            return submissions_view.load(store, get_ws(store))
        return await asyncio.to_thread(work)

    @reactive.effect
    def _subs_done():
        if subs_task.status() == "success":
            subs.set(subs_task.result())
        elif subs_task.status() == "error" and not (JM.busy() or isinstance(subs_task.error(), PermissionError)):
            ui.notification_show("Could not read the submissions: %s" % subs_task.error(), type="error", duration=12)

    @reactive.extended_task
    async def wiring_task():
        def work():
            store = get_store()
            return wiring_view.load(store, get_ws(store))
        return await asyncio.to_thread(work)

    @reactive.effect
    def _wiring_done():
        if wiring_task.status() == "success":
            wiring.set(wiring_task.result())
        elif wiring_task.status() == "error" and not (JM.busy() or isinstance(wiring_task.error(), PermissionError)):
            ui.notification_show("Could not read the lookup and wiring files: %s" % wiring_task.error(), type="error", duration=12)

    @reactive.effect
    @reactive.event(input.refresh)
    def _refresh():
        if JM.busy():
            ui.notification_show("A job is running; the overview refreshes when it ends.", duration=5)
            return
        ov_task()
        subs_task()
        wiring_task()
        if not rules_text() or rules_text().startswith("The rules could not"):
            rules_task()

    # ---------------------------------------------------------------- jobs
    def is_operator():
        u = user()
        return bool(u and u["role"] == "operator")

    def start(title, fn, operator=True):
        u = user()
        if not u:
            return
        if operator and not is_operator():
            ui.notification_show("Only operators can do this.", type="warning")
            return
        if JM.busy():
            ui.notification_show("A job is already running: %s" % JM.current.title, type="warning")
            return
        explore.free_memory()
        try:
            JM.start(title, u, fn)
        except RuntimeError as e:
            ui.notification_show(str(e), type="warning")

    @reactive.effect
    @reactive.event(input.j_unlock)
    def _unlock_ask():
        if not is_operator() or JM.busy():
            return
        lk = get_store().lock_info()
        if not lk:
            ui.notification_show("There is no lock any more.", duration=4)
            ov_task()
            return
        ui.modal_show(ui.modal(
            ui.p("%s started '%s' at %s and the folder is still locked." % (lk.get("who"), lk.get("what"), lk.get("since", "")[:16].replace("T", " "))),
            ui.p("Release the lock only if that job is not running any more (the app was restarted, or the job crashed). If someone is "
                 "really running it, for example from their PC, releasing the lock lets two jobs write to the folder at the same time."),
            title="Release the lock?", easy_close=True,
            footer=ui.TagList(ui.modal_button("Cancel"), ui.input_action_button("j_unlock_yes", "Release the lock", class_="btn-danger"))))

    @reactive.effect
    @reactive.event(input.j_unlock_yes)
    def _unlock_do():
        ui.modal_remove()
        u = user()
        if not u or not is_operator() or JM.busy():
            return
        try:
            st = get_store()
            old = st.break_lock()
            if old:
                st.log_activity(u["name"], "Release the lock", "ok",
                                "lock held by %s for '%s' since %s" % (old.get("who"), old.get("what"), old.get("since", "")))
        except StoreError as e:
            ui.notification_show("Could not release the lock: %s" % e, type="error")
            return
        ui.notification_show("The lock is released.", duration=5)
        ov_task()

    @reactive.effect
    @reactive.event(input.j_backup)
    def _j1():
        start("Back up the live file", pipelines.p_backup, operator=False)

    pending_dup = reactive.Value(None)      # ("build" | "all", mode) waiting for the operator's yes

    def start_with_duplicates(kind):
        """Build / whole cycle with the duplicates choice. Removing records is asked once before it starts."""
        try:
            mode = input.c_dup()
        except Exception:
            mode = "none"
        if mode not in ("complete", "first"):
            mode = "none"
        title = "Build the next version" if kind == "build" else "Run the whole cycle"
        try:
            scope_mode = input.c_scope()
        except Exception:
            scope_mode = "due"

        def make(m):
            return pipelines.make_build(m) if kind == "build" else pipelines.make_all(m, scope_mode)
        if mode == "none":
            start(title, make("none"))
            return
        if not is_operator() or JM.busy():
            start(title, make("none"))      # shows the usual 'operators only' / 'a job is running' message
            return
        pending_dup.set((kind, mode, scope_mode))
        ui.modal_show(ui.modal(
            ui.p("This build will remove the extra copy of every record that was entered twice (same names, same population and results), "
                 "keeping %s. Records with the same names but other figures are never removed." %
                 ("the most complete record" if mode == "complete" else "the first record")),
            ui.p("To see which records that is first, close this window and use 'Find duplicates' in the Quality & compare tab. "
                 "The Check step then shows the number of duplicates before and after, and the quality report lists every removed row." +
                 (" The whole cycle goes on to publish the result." if kind == "all" else "")),
            title="Remove duplicate records?", easy_close=True,
            footer=ui.TagList(ui.modal_button("Cancel"), ui.input_action_button("j_dup_yes", "Yes, remove them", class_="btn-danger"))))

    @reactive.effect
    @reactive.event(input.j_dup_yes)
    def _dup_go():
        ui.modal_remove()
        p = pending_dup()
        pending_dup.set(None)
        if not p:
            return
        kind, mode, scope_mode = p
        start(("Build the next version" if kind == "build" else "Run the whole cycle") + " (duplicates: %s)" % mode,
              pipelines.make_build(mode) if kind == "build" else pipelines.make_all(mode, scope_mode))

    @reactive.effect
    @reactive.event(input.j_build)
    def _j2():
        start_with_duplicates("build")

    @reactive.effect
    @reactive.event(input.j_check)
    def _j3():
        start("Check the newest build", pipelines.p_check)

    @reactive.effect
    @reactive.event(input.j_values)
    def _j4():
        start("Store the check_dp values", pipelines.p_values)

    @reactive.effect
    @reactive.event(input.j_publish)
    def _j5():
        start("Publish the data and the dictionary", pipelines.p_publish)

    @reactive.effect
    @reactive.event(input.j_all)
    def _j7():
        start_with_duplicates("all")

    pending_auto = reactive.Value(None)

    @reactive.effect
    @reactive.event(input.j_auto)
    def _j_auto():
        if not is_operator() or JM.busy():
            start("Autopilot", pipelines.make_autopilot())      # shows the usual message
            return
        try:
            mode = input.c_dup()
        except Exception:
            mode = "none"
        if mode not in ("complete", "first"):
            mode = "none"
        try:
            scope_mode = input.c_scope()
        except Exception:
            scope_mode = "due"
        try:
            publish = input.c_publish() != "prepare"
        except Exception:
            publish = True
        pending_auto.set((mode, scope_mode, publish))
        ui.modal_show(ui.modal(
            ui.p("The autopilot will run the whole cycle and PUBLISH the result to SharePoint (the data file and its dictionary) if the check passes. "
                 "The live file is backed up first, and the cycle stops at the first problem without publishing. After the publish the live file is read "
                 "back and compared with the build." if publish else
                 "The autopilot will run the whole cycle up to the check and stop BEFORE the publish: the live file on SharePoint stays as it is, "
                 "and you publish when you have read the check report."),
            ui.p(("It will also remove the extra copy of each duplicate record (%s). " % mode) if mode != "none" else "Duplicates are only listed, none removed. ",
                 "Scope: %s." % pipelines.SCOPE_CHOICES.get(scope_mode, scope_mode)),
            title="Run the autopilot?", easy_close=True,
            footer=ui.TagList(ui.modal_button("Cancel"), ui.input_action_button("j_auto_yes", "Yes, run it", class_="btn-who"))))

    @reactive.effect
    @reactive.event(input.j_auto_yes)
    def _j_auto_go():
        ui.modal_remove()
        p = pending_auto()
        pending_auto.set(None)
        if p:
            start("Autopilot (duplicates: %s, scope: %s, %s)" % (p[0], p[1], "publish" if p[2] else "prepare only"), pipelines.make_autopilot(*p))

    @reactive.effect
    @reactive.event(input.s_inspect)
    def _s_inspect():
        start("Inspect the submissions", pipelines.p_sub_inspect)

    def decide(action):
        d = subs()
        fid = input.s_file()
        if not d or not fid:
            ui.notification_show("Choose a file first (inspect the submissions if the list is empty).", type="warning")
            return
        if fid.startswith("grp:"):
            g = d.get("groups", {}).get(fid[4:])
            if not g:
                return
            ids = [r["id"] for r in d["rows"] if r["id"] in g["ids"] and not (action == "accept" and r["Status"] == "blocked")]
            start("%s all %d versions of %s" % ("Accept" if action == "accept" else "Reject", len(ids), g["label"].split(": ", 1)[-1]),
                  pipelines.make_sub_decide_many(action, ids, (input.s_note() or "").strip()))
            return
        row = next((r for r in d["rows"] if r["id"] == fid), None)
        if row is None:
            return
        if action == "accept" and row["Status"] == "blocked":
            ui.notification_show("A blocked file cannot be accepted: %s" % row["Why"], type="warning", duration=10)
            return
        start("%s %s" % ("Accept" if action == "accept" else "Reject", row["File"]),
              pipelines.make_sub_decide(action, fid, (input.s_note() or "").strip()))

    @reactive.effect
    @reactive.event(input.s_accept)
    def _s_accept():
        d = subs()
        fid = input.s_file()
        names, label = _sel_names(d, fid)
        if not names:
            decide("accept")           # shows the usual 'choose a file first' message
            return
        if not is_operator() or JM.busy():
            decide("accept")           # shows the usual 'operators only' / 'a job is running' message
            return
        try:
            p = accept_preview.preview(get_ws(), names)
        except Exception:
            p = None
        ui.modal_show(ui.modal(
            ui.p(ui.strong(label.split(": ", 1)[-1] if label else ", ".join(names))),
            _preview_ui(p, compact=True),
            title="Accept this file?", easy_close=True, size="l",
            footer=ui.TagList(ui.modal_button("Cancel"), ui.input_action_button("s_accept_yes", "Yes, accept", class_="btn-who"))))

    @reactive.effect
    @reactive.event(input.s_accept_yes)
    def _s_accept_yes():
        ui.modal_remove()
        decide("accept")

    @reactive.effect
    @reactive.event(input.s_reject)
    def _s_reject():
        decide("reject")

    @reactive.effect
    @reactive.event(input.q_inspect)
    def _j8():
        start("Inspect %s" % input.q_source(), pipelines.make_inspect(input.q_source(), input.q_country().strip()), operator=False)

    @reactive.effect
    @reactive.event(input.q_dups)
    def _q_dups():
        start("Find duplicates in %s" % input.d_source(), pipelines.make_duplicates(input.d_source(), input.d_country().strip()), operator=False)

    @reactive.effect
    @reactive.event(input.q_compare)
    def _j9():
        start("Compare %s with %s" % (input.q_a(), input.q_b()), pipelines.make_compare(input.q_a(), input.q_b()), operator=False)

    # job console + finished-job refresh
    seen_done = reactive.value(None)

    @render.code
    def console():
        reactive.invalidate_later(1.5)
        j = JM.current
        if j is None:
            return "No job has run in this session of the server yet."
        head = "%s  [%s]  started %s by %s\n%s\n" % (j.title, j.status.upper(), j.started.strftime("%H:%M:%S"), j.user, "-" * 60)
        return head + j.text()

    @render.ui
    def job_badge():
        reactive.invalidate_later(2)
        j = JM.current
        if j is None:
            return ui.span()
        kind = {"running": "wait", "done": "ok", "failed": "bad"}[j.status]
        return pill("%s: %s" % (j.title, j.status), kind)

    @reactive.effect
    def _after_job():
        reactive.invalidate_later(3)
        j = JM.last
        if j is not None and j is not seen_done.get() and j.status in ("done", "failed") and not JM.busy():
            seen_done.set(j)
            ui.notification_show("%s: %s" % (j.title, j.status), type="message" if j.status == "done" else "error", duration=8)
            with reactive.isolate():
                if user() is not None:
                    ov_task()
                    subs_task()
                    wiring_task()

    # ---------------------------------------------------------------- scope and lookup wiring
    @reactive.effect
    @reactive.event(input.w_scope)
    def _w_scope():
        mode = input.w_mode()
        if mode not in scope_refresh.MODES:
            mode = "scope"
        start("Refresh the scope (%s)" % mode, pipelines.make_scope_refresh(mode))

    @reactive.effect
    @reactive.event(input.w_propose)
    def _w_propose():
        start("Propose the lookup fixes", pipelines.p_lookup_propose)

    @reactive.effect
    @reactive.event(input.w_corr)
    def _w_corr():
        start("Preview the decided corrections", pipelines.p_corrections_preview)

    @reactive.effect
    @reactive.event(input.w_adopt)
    def _w_adopt():
        if not is_operator() or JM.busy():
            start("Adopt the lookup fixes", pipelines.make_lookup_adopt())      # shows the usual message
            return
        ui.modal_show(ui.modal(
            ui.p("This writes the proposed fixes as decided lines into corrections.csv (a live campaign renamed to the lookup name) and "
                 "lookup_overrides.csv (a round added to the lookup, a campaign entered twice removed), saves both to the SharePoint folder "
                 "and keeps the old files as .bak copies. Nothing in the live file changes now: the next Build applies the lines."),
            ui.p("Review the proposals first (Propose the lookup fixes, then the tables below). Only the lines the evidence decides are adopted; "
                 "the others stay listed as 'review'."),
            title="Adopt the proposed fixes?", easy_close=True,
            footer=ui.TagList(ui.modal_button("Cancel"), ui.input_action_button("w_adopt_yes", "Yes, adopt them", class_="btn-who"))))

    @reactive.effect
    @reactive.event(input.w_adopt_yes)
    def _w_adopt_go():
        ui.modal_remove()
        start("Adopt the lookup fixes", pipelines.make_lookup_adopt())

    @reactive.effect
    @reactive.event(input.w_close)
    def _w_close():
        d = wiring()
        key = input.w_round()
        if not d or not key:
            ui.notification_show("Choose a pending round first.", type="warning")
            return
        start("Close the pending round %s" % key, pipelines.make_pending_close(key, (input.w_note() or "").strip()))

    def wgrid(name, cap=300):
        d = wiring()
        df = (d or {}).get(name)
        if df is None or len(df) == 0:
            return render.DataGrid(pd.DataFrame({"": ["nothing"]}), width="100%")
        return render.DataGrid(df.head(cap).astype(str), height="300px", width="100%")

    @render.data_frame
    def w_issues():
        return wgrid("issues")

    @render.data_frame
    def w_accepted():
        return wgrid("accepted")

    @render.data_frame
    def w_pcorr():
        return wgrid("p_corr")

    @render.data_frame
    def w_pchg():
        return wgrid("p_chg")

    @render.data_frame
    def w_pskip():
        return wgrid("p_skip")

    # ---------------------------------------------------------------- pending admin data
    PEND_SHEETS = {"Pending_review": "The list above (the executive review's definition): Due, Not due, old, not in scope",
                   "Pending_districts": "Districts still missing, by round (Due and Not due rounds)", "Older_partial": "Older rounds, partly received (reference)",
                   "Held_not_pending": "Rounds on hold or test campaigns with no data (not pending)",
                   "Pending_now": "Pending now: nothing received, ask the country", "Check_other_name": "To check: the data may be under another campaign name",
                   "Date_differs_in_live": "In the live file, but at another date", "Received_not_in_live": "Received in a file, not in the live file yet",
                   "Not_yet_due": "Lookup view: not yet due (started less than 15 days ago)", "Resolved": "Resolved: the data arrived",
                   "Closed": "Closed by a person", "Older_rounds_no_data": "Older rounds with no data (reference)"}

    def pend_df(name):
        d = wiring()
        df = ((d or {}).get("pend_all") or {}).get(name)
        if df is None:
            return pd.DataFrame()
        try:
            c = input.p_country()
        except Exception:
            c = "All"
        if c and c != "All":
            if "Country" in df.columns:
                df = df[df["Country"].astype(str) == c]
            elif "Round" in df.columns:
                df = df[df["Round"].astype(str).str.upper().str.startswith(c.upper() + "|")]
        return df

    @reactive.effect
    def _pend_selects():
        d = wiring()
        if not d:
            return
        pa = d.get("pend_all") or {}
        countries = set()
        for df in pa.values():
            if hasattr(df, "columns") and "Country" in df.columns:
                countries |= set(df["Country"].dropna().astype(str))
        countries = sorted(countries)
        with reactive.isolate():
            try:
                cur = input.p_country()
            except Exception:
                cur = "All"
        ui.update_select("p_country", choices=["All"] + countries, selected=cur if cur in countries else "All")
        pv = d.get("pview")
        if pv is not None and len(pv):
            years = sorted({str(int(y)) for y in pv["_start"].dt.year.dropna()}, reverse=True)
            with reactive.isolate():
                try:
                    cy = input.p_year()
                except Exception:
                    cy = "All"
            ui.update_select("p_year", choices=["All"] + years, selected=cy if cy in years else "All")
        pend = pa.get("Pending_review")
        if pend is None:
            pend = pa.get("Pending_now")
        choices = {}
        if pend is not None and len(pend):
            for _, r in pend.iterrows():
                if "Status" in r.index and str(r["Status"]) not in ("Due", "Not due", "Old: confirm closed", "Not in scope yet", "To check: district names differ"):
                    continue
                choices[wiring_view.round_key(r)] = "%s | %s | %s (planned %s)" % (r["Country"], r["Campaign"], r["Round"], str(r["Planned_start"])[:10])
        ui.update_select("w_round", choices=choices)

    def pview_filtered():
        """The combined pending view with the filters of the tab: country, status, year, month, last X months."""
        d = wiring()
        df = (d or {}).get("pview")
        if df is None or len(df) == 0:
            return pd.DataFrame(columns=wiring_view.VIEW_COLUMNS + ["_start"])

        def val(name, default):
            try:
                v = input[name]()
                return default if v is None else v
            except Exception:
                return default
        c, st, yr, mo, last = val("p_country", "All"), val("p_status", "All"), val("p_year", "All"), val("p_month", "All"), val("p_last", 0)
        if c != "All":
            df = df[df["Country"].astype(str) == c]
        if st != "All":
            df = df[df["Status"] == st]
        if yr != "All":
            df = df[df["_start"].dt.year == int(yr)]
        if mo != "All" and mo in MONTHS:
            df = df[df["_start"].dt.month == MONTHS.index(mo) + 1]
        try:
            last = int(last or 0)
        except (TypeError, ValueError):
            last = 0
        if last > 0:
            df = df[df["_start"] >= (pd.Timestamp.now().normalize() - pd.DateOffset(months=last))]
        return df

    @render.ui
    def pend_tiles():
        d = wiring()
        if d is None:
            return ui.p("Reading the pending list ... (one moment)", class_="note")
        pa = d.get("pend_all") or {}
        if not pa:
            return ui.p("No pending list yet: run 'Inspect the submissions' or 'Refresh the pending list'.", class_="note")
        v = pview_filtered()
        cnt = lambda s_: int((v["Status"] == s_).sum()) if len(v) else 0
        n = lambda k: len(pa.get(k, []))
        delay = pd.to_numeric(v["Delay (days past due)"], errors="coerce").max() if len(v) else None
        longest = ("longest delay: %d days past due" % delay) if delay is not None and delay == delay else "round started more than 14 days ago"
        chk = cnt("To check: district names differ") + cnt("To check: other campaign name") + cnt("Other date in live")
        return ui.layout_columns(
            tile("Due", str(cnt("Due")), longest),
            tile("Not due", str(cnt("Not due")), "started within the last 14 days"),
            tile("To check", str(chk), "district names, other campaign name or date"),
            tile("Received, not in live", str(cnt("Received, not in live")), "held back or already there"),
            tile("Not in scope / old", "%d / %d" % (cnt("Not in scope yet"), cnt("Old: confirm closed")), "the lookup lists them, the scope does not / confirm closed"),
            tile("Resolved / closed", "%d / %d" % (n("Resolved"), n("Closed")), "all time, not filtered"),
            col_widths=[4, 4, 4, 4, 4, 4])

    @render.data_frame
    def p_view():
        v = pview_filtered()
        if len(v) == 0:
            return render.DataGrid(pd.DataFrame({"": ["nothing for these filters"]}), width="100%")
        return render.DataGrid(v[wiring_view.GRID_COLUMNS].astype(str), height="460px", width="100%")

    @render.ui
    def p_note():
        v = pview_filtered()
        if len(v) == 0 or "Next step" not in v.columns:
            return ui.div()
        items = []
        for st in wiring_view.REVIEW_STATUSES:
            notes = sorted({str(x) for x in v.loc[v["Status"] == st, "Next step"].dropna() if str(x).strip() and str(x) != "None"})
            if notes:
                items.append(ui.p(ui.strong(st + ": "), " ".join(notes), class_="note", style="margin:2px 0;"))
        return ui.div(ui.h6("Note: next step", style="margin-top:10px;"), *items) if items else ui.div()

    @render.download(filename="Pending_admin_data_view.xlsx")
    def p_dl_view():
        v = pview_filtered()
        buf = io.BytesIO()
        v[wiring_view.GRID_COLUMNS].to_excel(buf, index=False, sheet_name="Pending view")
        yield buf.getvalue()

    @render.data_frame
    def p_table():
        try:
            sheet = input.p_sheet()
        except Exception:
            sheet = "Pending_review"
        df = pend_df(sheet)
        if len(df) == 0:
            return render.DataGrid(pd.DataFrame({"": ["nothing"]}), width="100%")
        return render.DataGrid(df.head(500).astype(str), height="380px", width="100%")

    @render.data_frame
    def p_bycountry():
        d = wiring()
        df = ((d or {}).get("pend_all") or {}).get("By_country")
        if df is None or len(df) == 0:
            return render.DataGrid(pd.DataFrame({"": ["nothing"]}), width="100%")
        return render.DataGrid(df.astype(str), height="320px", width="100%")

    @render.download(filename="Pending_admin_data.xlsx")
    def p_dl():
        yield (get_ws().workspace / "submissions" / "Pending_admin_data.xlsx").read_bytes()

    @reactive.effect
    @reactive.event(input.p_refresh)
    def _p_refresh():
        start("Refresh the pending list", pipelines.p_pending_refresh)

    @render.download(filename="lookup_fix_proposals.xlsx")
    def w_dl_prop():
        yield (get_ws().workspace / "submissions" / "lookup_fix_proposals.xlsx").read_bytes()

    @render.ui
    def wiring_ui():
        d = wiring()
        op = is_operator()
        if d is None:
            return ui.p("Reading the lookup and wiring files ... (one moment)", class_="note")
        st = d["scope_status"]
        sc = d["scope_in_store"]
        needs = ui.tags.ul(*[ui.tags.li(("met: " if ok else "MISSING: ") + n + ("" if ok else " - " + why)) for n, ok, why in st["items"]])
        scope_card = ui.div(
            ui.h5("1  Scope"),
            ui.p("The scope file lists the districts each GPEI round plans (with the standardized geo codes). The refresh reads the GPEI API, "
                 "runs R with the geo reference kept in the SharePoint folder (geo_reference/), adds the GPEI round facts, then saves scope_.csv in "
                 "the inputs of the SharePoint folder, where the engine reads it. Nothing is published. It needs R on the machine that runs the "
                 "app: run it from the PC.", class_="note"),
            ui.p(ui.strong("In the SharePoint folder: "),
                 ("scope_.csv, %.1f MB, saved %s" % (sc["size"] / 1024 ** 2, sc["modified"])) if sc else "no scope_.csv yet"),
            needs,
            ui.input_select("w_mode", "What to run", choices=dict(scope_refresh.MODES), width="100%"),
            (ui.input_action_button("w_scope", "Refresh the scope", class_="btn-who") if op else ui.span("operators only", class_="note")),
            ui.p("" if st["ready"] else "Some needs are missing, so the job will stop at once and say which.", class_="note"),
            class_="stepcard")
        prop_btns = ui.div(
            ui.input_action_button("w_propose", "Propose the lookup fixes", class_="btn-who"),
            ui.input_action_button("w_adopt", "Adopt the proposed fixes", class_="btn-outline-danger", style="margin-left:8px;"),
            ui.input_action_button("w_corr", "Preview the decided corrections", class_="btn-outline-secondary", style="margin-left:8px;"),
            (ui.download_button("w_dl_prop", "Proposals (xlsx)", class_="btn-outline-secondary", style="margin-left:8px;") if d["has_proposals"] else ui.span()),
        ) if op else ui.p("Only operators propose, adopt or close.", class_="note")
        cl, ov_ = d["corrections_lines"], d["overrides_lines"]
        wire_card = ui.div(
            ui.h5("2  Lookup wiring"),
            ui.p("Where the live file names a campaign or round that the lookup does not have, the engine looks for evidence in the scope and the GPEI round "
                 "windows. 'Propose' lists what the evidence supports (nothing changes). 'Adopt' writes it as decided lines that every build applies. "
                 "A round inside its GPEI window, or within 35 days of it and matching its districts, is accepted and not an issue.", class_="note"),
            ui.p(ui.strong("Decided now: "),
                 "%s correction line(s), %s lookup change(s)." % ("?" if cl is None else cl, "?" if ov_ is None else ov_)),
            prop_btns, class_="stepcard", style="margin-top:14px;")
        return ui.div(
            scope_card, wire_card,
            ui.h5("3  What the last inspection and proposal found", style="margin-top:14px;"),
            ui.p("Read from the last 'Inspect the submissions' and 'Propose the lookup fixes'. Run them again after a scope refresh.", class_="note"),
            ui.accordion(
                ui.accordion_panel("Lookup issues (rounds in the live file the lookup cannot place)", ui.output_data_frame("w_issues")),
                ui.accordion_panel("Accepted by the GPEI round window", ui.output_data_frame("w_accepted")),
                ui.accordion_panel("Proposed: live campaign renamed to the lookup name", ui.output_data_frame("w_pcorr")),
                ui.accordion_panel("Proposed: changes to the lookup", ui.output_data_frame("w_pchg")),
                ui.accordion_panel("Not proposed (needs a person)", ui.output_data_frame("w_pskip")),
                id="w_more", open=False),
            ui.p("The rounds with no admin data received are in the tab Pending admin data.", class_="note", style="margin-top:12px;"))

    # ---------------------------------------------------------------- explore
    @reactive.extended_task
    async def find_task(spec, country, province, district, response, vaccine, round_, date):
        return await asyncio.to_thread(explore.find, get_ws(), spec, country, province, district, response, vaccine, round_, date)

    @reactive.effect
    @reactive.event(input.x_go)
    def _find():
        if JM.busy():
            ui.notification_show("A job is running; try again when it ends (memory).", type="warning")
            return
        ui.notification_show("Reading the file (the first time takes about a minute) ...", duration=6)
        find_task(input.x_source(), input.x_country(), input.x_province(), input.x_district(), input.x_response(),
                  input.x_vaccine(), input.x_round(), input.x_date())

    @reactive.effect
    def _find_done():
        if find_task.status() == "success":
            last_find.set(find_task.result())
        elif find_task.status() == "error":
            ui.notification_show("Search failed: %s" % find_task.error(), type="error", duration=10)

    @render.ui
    def x_count():
        r = last_find()
        if r is None:
            return ui.p("Choose a source and filters, then Search.", class_="note")
        t, total, label = r
        extra = " (showing the first %d)" % len(t) if total > len(t) else ""
        return ui.p("%s: %d record(s) match%s." % (label, total, extra), class_="note")

    @render.data_frame
    def x_table():
        r = last_find()
        return render.DataGrid(r[0] if r else pd.DataFrame(), height="520px", filters=True)

    @render.download(filename="records.csv")
    def x_csv():
        r = last_find()
        yield (r[0] if r else pd.DataFrame()).to_csv(index=False).encode("utf-8-sig")

    # ---------------------------------------------------------------- live data
    lv = reactive.value(None)          # {"slim": the columns the tab works on, "label", "spec", "at"}

    @reactive.extended_task
    async def lv_task(spec):
        def work():
            df, label = explore.load_frame(get_ws(), spec)
            return {"slim": livedata.slim(df), "label": label, "spec": spec, "at": time.strftime("%Y-%m-%d %H:%M"), "columns": list(df.columns)}
        return await asyncio.to_thread(work)

    @reactive.effect
    @reactive.event(input.lv_load)
    def _lv_load():
        if JM.busy():
            ui.notification_show("A job is running; try again when it ends (memory).", type="warning")
            return
        ui.notification_show("Reading the file (the first time takes about a minute) ...", duration=6)
        lv_task(input.lv_source())

    @reactive.effect
    def _lv_done():
        if lv_task.status() == "success":
            lv.set(lv_task.result())
        elif lv_task.status() == "error":
            ui.notification_show("Could not read the data: %s" % lv_task.error(), type="error", duration=10)

    @reactive.effect
    def _lv_choices():
        d = lv()
        if not d:
            return
        sl = d["slim"]
        ui.update_selectize("lv_country", choices=livedata.choices(sl, "Country"), selected=[])
        ui.update_selectize("lv_response", choices=livedata.choices(sl, "Response"), selected=[], server=True)
        ui.update_selectize("lv_vaccine", choices=livedata.choices(sl, "Vaccine_type"), selected=[])
        ui.update_selectize("lv_round", choices=livedata.choices(sl, "Round_Add"), selected=[])
        ui.update_select("lv_year", choices=["All"] + livedata.year_choices(sl), selected="All")
        ui.update_selectize("lv_colpick", choices=d.get("columns", []), selected=[])

    @reactive.effect
    def _lv_province():
        d = lv()
        if not d:
            return
        sl, c = d["slim"], (input.lv_country() or ())
        sub_ = sl[sl["Country"].isin(c)] if c else sl
        with reactive.isolate():
            cur = list(input.lv_province() or ())
        ch = livedata.choices(sub_, "Province")
        ui.update_selectize("lv_province", choices=ch, selected=[x for x in cur if x in ch])

    @reactive.effect
    def _lv_district():
        d = lv()
        if not d:
            return
        sl, c, pv = d["slim"], (input.lv_country() or ()), (input.lv_province() or ())
        sub_ = sl[sl["Country"].isin(c)] if c else sl
        if pv:
            sub_ = sub_[sub_["Province"].isin(pv)]
        with reactive.isolate():
            cur = list(input.lv_district() or ())
        ch = livedata.choices(sub_, "District")
        ui.update_selectize("lv_district", choices=ch, selected=[x for x in cur if x in ch], server=True)

    @reactive.calc
    def lv_f():
        d = lv()
        if not d:
            return None
        return livedata.apply_filters(
            d["slim"], input.lv_country() or (), input.lv_province() or (), input.lv_district() or (), input.lv_response() or (),
            input.lv_vaccine() or (), input.lv_round() or (), input.lv_year(), input.lv_month(), input.lv_last())

    @reactive.effect
    @reactive.event(input.lv_reset)
    def _lv_reset():
        for i in ("lv_country", "lv_province", "lv_district", "lv_response", "lv_vaccine", "lv_round"):
            ui.update_selectize(i, selected=[])
        ui.update_select("lv_year", selected="All")
        ui.update_select("lv_month", selected="All")
        ui.update_numeric("lv_last", value=0)

    @render.ui
    def lv_status():
        d, f = lv(), lv_f()
        if d is None:
            return ui.p("Not loaded yet: choose the source and click 'Load the data'.", class_="note", style="margin-top:34px;")
        return ui.p("%s, loaded %s: %s records in total, %s match the filters." % (
            d["label"], d["at"], livedata.fmt_int(len(d["slim"])), livedata.fmt_int(len(f))), class_="note", style="margin-top:34px;")

    @render.ui
    def lv_tiles():
        f = lv_f()
        if f is None:
            return ui.div()
        t = livedata.totals(f)
        cov = livedata.coverage(f, "country")
        u, r = int(cov[livedata.COV_COLUMNS[1]].sum()) if len(cov) else 0, int(cov[livedata.COV_COLUMNS[2]].sum()) if len(cov) else 0
        return ui.layout_columns(
            tile("Records", livedata.fmt_int(t["records"]), "%s without a date" % livedata.fmt_int(t["no_date"]) if t["no_date"] else "rows of the live file"),
            tile("Countries", str(t["countries"]), "%s districts" % livedata.fmt_int(t["districts"])),
            tile("Responses", livedata.fmt_int(t["responses"]), "campaign names"),
            tile("Target (polio)", livedata.fmt_compact(t["target"]), "sum of PopPolio"),
            tile("Vaccinated (polio)", livedata.fmt_compact(t["vaccinated"]), "sum of TotalNbrVaccPolio"),
            tile("Districts at 95% or more", ("%.0f%%" % (100.0 * r / u)) if u else "-", "%s of %s district-rounds" % (livedata.fmt_int(r), livedata.fmt_int(u))),
            col_widths=[2, 2, 2, 2, 2, 2])

    def lv_measure():
        m = input.lv_measure()
        return m if m in livedata.MEASURES else "records"

    @render.ui
    def lv_ch_country():
        f = lv_f()
        if f is None:
            return ui.p("Load the data first.", class_="note")
        m = lv_measure()
        return ui.HTML(livedata.hbar(livedata.aggregate(f, "country", m), aria="%s by country" % livedata.MEASURES[m]))

    @render.ui
    def lv_ch_time():
        f = lv_f()
        if f is None:
            return ui.p("Load the data first.", class_="note")
        m = lv_measure()
        g = input.lv_tgrp() if input.lv_tgrp() in ("year", "month") else "year"
        return ui.HTML(livedata.vbar(livedata.aggregate(f, g, m), aria="%s by %s of the start date" % (livedata.MEASURES[m], g)))

    @render.ui
    def lv_ch_by():
        f = lv_f()
        if f is None:
            return ui.p("Load the data first.", class_="note")
        m, by = lv_measure(), (input.lv_by() if input.lv_by() in ("vaccine", "response", "round") else "vaccine")
        items = livedata.aggregate(f, by, m)
        note = ui.p("The 25 largest of %d are shown." % len(items), class_="note") if by == "response" and len(items) > 25 else ui.span()
        return ui.TagList(ui.HTML(livedata.hbar(livedata.top(items, 25) if by == "response" else items, aria="%s by %s" % (livedata.MEASURES[m], by))), note)

    def lv_cov():
        f = lv_f()
        if f is None:
            return None
        by = input.lv_covby() if input.lv_covby() in ("country", "year", "vaccine", "response", "round") else "country"
        return livedata.coverage(f, by)

    @render.ui
    def lv_ch_cov():
        c = lv_cov()
        if c is None:
            return ui.p("Load the data first.", class_="note")
        return ui.HTML(livedata.coverage_chart(c))

    @render.data_frame
    def lv_cov_table():
        c = lv_cov()
        if c is None or len(c) == 0:
            return render.DataGrid(pd.DataFrame({"": ["nothing"]}), width="100%")
        return render.DataGrid(c, height="260px", width="100%")

    @render.ui
    def lv_count():
        f = lv_f()
        if f is None:
            return ui.p("Load the data first.", class_="note")
        extra = " The table shows the first 1,000; the downloads have all of them, with every column." if len(f) > 1000 else ""
        return ui.p("%s record(s) match the filters.%s" % (livedata.fmt_int(len(f)), extra), class_="note")

    @render.data_frame
    def lv_table():
        f = lv_f()
        if f is None or len(f) == 0:
            return render.DataGrid(pd.DataFrame({"": ["nothing to show"]}), width="100%")
        t = f[livedata.TABLE_COLUMNS].head(1000).copy()
        t["SIA_date"] = t["SIA_date"].astype(str).str[:10]
        return render.DataGrid(t.astype(str), height="520px", filters=True, width="100%")

    def lv_full():
        d, f = lv(), lv_f()
        df, _ = explore.load_frame(get_ws(), d["spec"])
        full = df.loc[f.index].copy()
        full.insert(0, "Excel_row", full.index + 2)
        return full

    @render.download(filename=lambda: "Live_data_%s.csv" % time.strftime("%Y%m%d"))
    def lv_dl_csv():
        yield livedata.records_csv(lv_full())

    @render.download(filename=lambda: "Live_data_%s.xlsx" % time.strftime("%Y%m%d"))
    def lv_dl_xlsx():
        yield livedata.records_xlsx(lv_full())

    # ---- drill-down: country > province > district > records
    lv_dd = reactive.value({"country": None, "province": None, "district": None})

    def dd_level(p):
        for l in livedata.LEVELS:
            if p.get(l) is None:
                return l
        return "records"

    @reactive.effect
    @reactive.event(lv)
    def _dd_new_load():
        lv_dd.set({"country": None, "province": None, "district": None})

    @reactive.calc
    def dd_data():
        d0 = lv()                      # the whole live file: the drill-down does not use the filters above
        if not d0:
            return None
        f = d0["slim"]
        sub_ = livedata.drill_rows(f, lv_dd())
        lvl = dd_level(lv_dd())
        if lvl == "records":
            t = sub_[livedata.TABLE_COLUMNS].head(1000).copy()
            t["SIA_date"] = t["SIA_date"].astype(str).str[:10]
            return lvl, t.astype(str), sub_
        return lvl, livedata.drill(sub_, lvl), sub_

    @render.ui
    def lv_dd_path():
        d = dd_data()
        if d is None:
            return ui.p("Load the data first.", class_="note")
        p = lv_dd()
        parts = ["All countries"] + [p[l] for l in livedata.LEVELS if p.get(l) is not None]
        lvl, t, sub_ = d
        what = {"country": "Click a country to see its provinces.", "province": "Click a province to see its districts.",
                "district": "Click a district to see its records.", "records": "The records of this district."}[lvl]
        return ui.p(ui.strong(" \u203a ".join(parts)), "   %s of %s records of the live file.  %s" % (
            livedata.fmt_int(len(sub_)), livedata.fmt_int(len(lv()["slim"])), what), class_="note")

    @render.data_frame
    def lv_dd_table():
        d = dd_data()
        if d is None or len(d[1]) == 0:
            return render.DataGrid(pd.DataFrame({"": ["nothing to show"]}), width="100%")
        lvl, t, _ = d
        return render.DataGrid(t, height="440px", width="100%", filters=(lvl == "records"),
                               selection_mode="row" if lvl != "records" else "none")

    @reactive.effect
    async def _dd_click():
        try:
            sel = lv_dd_table.cell_selection()
        except Exception:
            return
        rows = tuple((sel or {}).get("rows") or ())
        if not rows:
            return
        with reactive.isolate():
            d, p = dd_data(), dict(lv_dd())
        if d is None or d[0] == "records" or rows[0] >= len(d[1]):
            return
        p[d[0]] = str(d[1].iloc[rows[0], 0])
        lv_dd.set(p)
        try:
            await lv_dd_table.update_cell_selection(None)
        except Exception:
            pass

    @reactive.effect
    @reactive.event(input.lv_dd_back)
    def _dd_back():
        p = dict(lv_dd())
        for l in reversed(livedata.LEVELS):
            if p.get(l) is not None:
                p[l] = None
                break
        lv_dd.set(p)

    @reactive.effect
    @reactive.event(input.lv_dd_top)
    def _dd_top():
        lv_dd.set({"country": None, "province": None, "district": None})

    @render.download(filename=lambda: "Live_data_drilldown_%s.csv" % time.strftime("%Y%m%d"))
    def lv_dd_dl():
        d = dd_data()
        if d is None:
            yield b""
            return
        lvl, t, sub_ = d
        if lvl == "records":
            df, _ = explore.load_frame(get_ws(), lv()["spec"])
            full = df.loc[sub_.index].copy()
            full.insert(0, "Excel_row", full.index + 2)
            yield livedata.records_csv(full)
        else:
            yield t.to_csv(index=False).encode("utf-8-sig")

    # ---- the Live file: every record and column of the loaded source, paged on the server
    lv_q = reactive.value("")
    MAIN_COLS = ["Country", "Province", "District", "Admin_3", "Response", "Round_Add", "Vaccine_type", "SIA_date", "Year",
                 "PopPolio", "TotalNbrVaccPolio", "CVPolio", "geo_code", "geo_match"]
    SEARCH_COLS = ("Country", "Province", "District", "Response", "Vaccine_type", "Round_Add")

    lv_auto = {"done": False}

    @reactive.effect
    def _lv_autoload():
        """The first time the tab is opened the live file is read, so it is there to look at without a click."""
        try:
            tab = input.tabs()
        except Exception:
            return
        if tab != "Live data" or user() is None:
            return
        with reactive.isolate():
            if lv() is not None or lv_auto["done"] or JM.busy():
                return
            lv_auto["done"] = True
            ui.notification_show("Reading the live file (the first time takes about a minute) ...", duration=8)
            lv_task(input.lv_source())

    @reactive.effect
    @reactive.event(input.lv_q_go)
    def _lv_q_go():
        lv_q.set(input.lv_qtext() or "")

    @reactive.effect
    @reactive.event(input.lv_q_clear)
    def _lv_q_clear():
        lv_q.set("")
        ui.update_text("lv_qtext", value="")

    @reactive.calc
    def lv_vidx():
        """The row labels of the loaded table that match the search (all of them without a search)."""
        d = lv()
        if not d:
            return None
        df, _ = explore.load_frame(get_ws(), d["spec"])
        q = (lv_q() or "").strip()
        if not q:
            return df.index
        m = pd.Series(False, index=df.index)
        for c in SEARCH_COLS:
            if c in df.columns:
                m |= df[c].str.contains(q, case=False, regex=False, na=False)
        return df.index[m]

    CELL_BUDGET = 3000000        # cells sent to the browser at once (rows x columns): the main columns of the whole file fit, all 166 columns do not

    def lv_columns(df):
        pick = [c for c in (input.lv_colpick() or ()) if c in df.columns]
        if pick:
            return pick
        if input.lv_cols() == "all":
            return list(df.columns)
        return [c for c in MAIN_COLS if c in df.columns]

    @render.ui
    def lv_v_info():
        d = lv()
        if d is None:
            return ui.p("Reading the live file ... (the first time takes about a minute; or click 'Load / reload the data').", class_="note")
        idx = lv_vidx()
        n = len(idx)
        ncols = len(lv_columns(pd.DataFrame(columns=d["columns"]))) + 1
        shown = min(n, max(1, CELL_BUDGET // ncols))
        q = (lv_q() or "").strip()
        msg = "%s rows%s, %d columns." % (livedata.fmt_int(n), (" match '%s'" % q) if q else " in the file", ncols)
        if shown < n:
            msg += " The first %s are in the table because of the number of columns; choose fewer columns or search to see the rest here. The downloads have everything." % livedata.fmt_int(shown)
        return ui.p(msg, class_="note")

    @render.data_frame
    def lv_v_grid():
        d = lv()
        if not d:
            return render.DataGrid(pd.DataFrame({"": ["The live file is not loaded yet."]}), width="100%")
        df, _ = explore.load_frame(get_ws(), d["spec"])
        cols = lv_columns(df)
        sel_ = lv_vidx()[: max(1, CELL_BUDGET // (len(cols) + 1))]
        t = df.loc[sel_, cols].copy()
        for c in ("SIA_date", "Date_Report", "DateOfOnset"):
            if c in t.columns:
                t[c] = t[c].str.replace(r" 00:00:00$", "", regex=True)
        t.insert(0, "Excel_row", (t.index + 2).astype(str))
        return render.DataGrid(t, height="620px", width="100%")

    def lv_view_full():
        df, _ = explore.load_frame(get_ws(), lv()["spec"])
        full = df.loc[lv_vidx()].copy()
        full.insert(0, "Excel_row", full.index + 2)
        return full

    @render.download(filename=lambda: "Live_file_%s.csv" % time.strftime("%Y%m%d"))
    def lv_v_csv():
        yield livedata.records_csv(lv_view_full())

    @render.download(filename=lambda: "Live_file_%s.xlsx" % time.strftime("%Y%m%d"))
    def lv_v_xlsx():
        yield livedata.records_xlsx(lv_view_full())

    # ---------------------------------------------------------------- overview
    @render.ui
    def overview_ui():
        d = ov()
        if d is None:
            return ui.p("Reading SharePoint ... (one moment)", class_="note")
        lv, dc, st = d["live"], d["dictionary"], d["state"]
        pub = st.get("published") or {}
        tiles = [
            tile("Live data file", lv.get("name", "not reachable") if lv["ok"] else "not reachable",
                 ("%s - %s by %s" % (lv["size"], lv["modified"], lv["by"])) if lv["ok"] else lv.get("error", "")),
            tile("Data dictionary", dc.get("name", "not reachable") if dc["ok"] else "not reachable",
                 ("%s - %s by %s" % (dc["size"], dc["modified"], dc["by"])) if dc["ok"] else dc.get("error", "")),
            tile("Last published", "v%s" % pub["version"] if pub.get("version") else "none yet",
                 pub.get("at", "") + ("  (backup %s)" % pub["backup_version"] if pub.get("backup_version") else "")),
            tile("Backups kept", str(len(d["backups"])), "newest: version %s" % d["backups"][0]["version"] if d["backups"] else "run a backup"),
        ]
        lock = d.get("lock")
        banner = ui.div(pill("Busy: %s is running '%s' since %s" % (lock.get("who"), lock.get("what"), lock.get("since", "")[:16]), "wait"),
                        ui.input_action_button("j_unlock", "Release the lock", class_="btn-sm btn-outline-danger", style="margin-left:10px;")
                        if is_operator() and not JM.busy() else None) if lock else ui.div()
        return ui.div(
            ui.layout_columns(*tiles, col_widths=[3, 3, 3, 3]),
            next_card(d),
            ui.div(banner, style="margin:6px 0;"),
            ui.p(ui.strong("SharePoint folder: "), "%s in total (%s). Older backups, builds, results and file versions are cleaned up automatically%s." %
                 (d["storage"]["total"], d["storage"]["parts"],
                  (" (last full clean-up %s: %s version(s), %s MB freed)" % (d["storage"]["cleaned"].get("at", "")[:16].replace("T", " "),
                                                                          d["storage"]["cleaned"].get("versions_removed", 0),
                                                                          d["storage"]["cleaned"].get("freed_mb", 0))) if d["storage"].get("cleaned") else ""),
                 class_="note") if d.get("storage") else ui.div(),
            ui.h5("Builds"),
            ui.output_data_frame("runs_table"),
            ui.h5("Backups of the live file", style="margin-top:18px;"),
            ui.output_data_frame("backups_table"),
        )

    def next_card(d):
        """What to do next, in plain words, from the live file, the backups, the builds and the submissions."""
        try:
            snap = status.snapshot(get_ws(), subs=subs(), live=d.get("live"), lock=d.get("lock"),
                                   last_job={"title": JM.last.title, "status": JM.last.status, "message": JM.last.message} if JM.last else None)
        except Exception as e:
            return ui.div(ui.p("The next steps could not be worked out (%s)." % e, class_="note"))
        mark = {"wait": "WAIT", "do": "DO", "look": "LOOK", "ok": "OK"}
        colour = {"wait": "#8a6d00", "do": "#0b6b3a", "look": "#0a58a6", "ok": "#555"}
        rows = [ui.div(ui.span(mark[a["level"]], style="display:inline-block;min-width:52px;font-weight:600;color:%s;" % colour[a["level"]]),
                       a["text"], ui.span("  (%s)" % a["go"], class_="note"), style="padding:4px 0;") for a in snap["next_actions"]]
        return ui.div(ui.h5("What to do next"),
                      ui.p("Worked out from the live file, the backups, the builds and the submissions. DO = a step that is safe and ready; LOOK = a person has to "
                           "decide or follow up. The same list is written to status.json after every job.", class_="note"),
                      *rows, class_="stepcard", style="margin:14px 0 6px;")

    @render.data_frame
    def runs_table():
        d = ov()
        return render.DataGrid(pd.DataFrame(d["runs"] if d else []), height="320px")

    @render.data_frame
    def backups_table():
        d = ov()
        return render.DataGrid(pd.DataFrame(d["backups"] if d else []), height="320px")

    # ---------------------------------------------------------------- cycle
    @render.ui
    def cycle_ui():
        d = ov()
        u = user()
        op = is_operator()
        cur = None
        if d and d["runs"]:
            unpub = [r for r in d["runs"] if not r["published"]]
            cur = unpub[0] if unpub else d["runs"][0]
        status = ui.div(pill("%s: %s" % (cur["version"], cur["state"]), "ok" if cur["state"] in ("published", "ready to publish") else "wait")) if cur else ui.div()

        def card(title, text, btn_id, label, primary=False):
            b = ui.input_action_button(btn_id, label, class_="btn-who" if primary else "btn-outline-secondary") if op or btn_id == "j_backup" else ui.span("operators only", class_="note")
            return ui.div(ui.h5(title), ui.p(text), b, class_="stepcard")
        sd = subs()
        sub_note = ui.p(ui.strong("Submissions: "), "%d accepted file(s) and %d file(s) taken by the automatic rules will be added to the next build as new records (%d clean new records; %d records are held back with a reason)." % (
                        sd["accepted"], sd["by_rules"], sd["clean_new"], sd["held_back"]),
                        class_="note") if sd and sd.get("configured") and (sd.get("accepted") or sd.get("by_rules")) else ui.div()
        return ui.div(
            ui.p("Every step runs on the server with the same engine as admin.py on the PC. Files are read from and saved to the "
                 "SharePoint folder, so nothing depends on this server staying up. Only one job runs at a time.", class_="note"),
            status, sub_note,
            (ui.div(ui.h5("Scope"),
                    ui.p("The scope is the evidence the engine uses to wire the campaigns of the live file to the lookup. Refreshing it takes 5 to 15 "
                         "minutes and needs R (on the PC). The Autopilot and the whole-cycle button follow this choice.", class_="note"),
                    ui.input_select("c_scope", None, choices=pipelines.SCOPE_CHOICES, selected="due", width="100%"),
                    class_="stepcard") if op else ui.div()),
            (ui.div(ui.h5("Duplicates"),
                    ui.p("A record entered twice (same names, same population and results) is always listed in the quality report. "
                         "Choose here whether the Build and the whole cycle also remove the extra copy. Records with the same names but "
                         "other figures are different units and are never removed. See them first with 'Find duplicates' in the "
                         "Quality & compare tab.", class_="note"),
                    ui.input_select("c_dup", None, choices=pipelines.DUP_MODES, selected="none", width="100%"),
                    class_="stepcard") if op else ui.div()),
            ((ui.div(ui.h5("Autopilot"),
                     ui.p("One button for the whole cycle, with nothing to decide on the way: the scope if it is due, the inspection of the submissions "
                          "(the automatic rules accept and fix what is safe), the build (lookup wired by the evidence, decided corrections applied, "
                          "accepted files added), the check, the check_dp values and the publish, then the pending list and the feedback of the "
                          "countries. It stops at the first problem and then nothing is published. At the end the log lists what is left for a "
                          "person (files no rule takes, rounds with nothing received). Nothing is sent to any country.", class_="note"),
                     ui.input_select("c_publish", "Publish", choices=pipelines.PUBLISH_CHOICES, selected="publish", width="100%"),
                     ui.input_action_button("j_auto", "Run the autopilot", class_="btn-who"),
                     ui.p("The duplicates choice above applies to the autopilot too.", class_="note"),
                     class_="stepcard", style="border:2px solid var(--who, #009ADE);")) if op else ui.div()),
            ui.layout_columns(
                ui.div(
                    card("1  Back up the live file", "Saves the file that is on SharePoint now as a new backup version (only if it changed).", "j_backup", "Back up now"),
                    card("2  Build the next version", "First refreshes the lookup from the GPEI API, then starts from the live file, adds the records of the accepted submissions, applies every rule and writes the build, dictionary, audit, quality report, feedback workbook and the fix list by country.", "j_build", "Build"),
                    card("3  Check", "Compares the build with the file it started from: columns, rows, wrong-country Responses, duplicates, errors.", "j_check", "Check"),
                ),
                ui.div(
                    card("4  Store the check_dp values", "Writes the check_dp values into the file (no Excel needed).", "j_values", "Store values"),
                    card("5  Publish", "Replaces the data file and then the data dictionary on SharePoint, keeps no version history there, backs up again. Stops if the live file changed since the build. Its last step cleans up the SharePoint folder (old versions, old builds and results, the recycle bin).", "j_publish", "Publish data + dictionary", True),
                    card("All steps", "Refresh the scope if it is due, inspect the submissions, build, check, store values and publish (with the clean-up) in one go. Stops at the first problem.", "j_all", "Run the whole cycle", True),
                ),
                col_widths=[6, 6]),
        )

    # ---------------------------------------------------------------- submissions
    @render.ui
    def subs_ui():
        d = subs()
        op = is_operator()
        if d is None:
            return ui.p("Reading the submissions ... (one moment)", class_="note")
        if not d.get("configured"):
            return ui.div(ui.p("The submissions folder is not connected. Set the variable OPS_SUBMISSIONS_SHARE_URL to the share link of the "
                               "Admin_data_submissions folder (see DEPLOY.md).", class_="note"), class_="stepcard")
        def short(r):
            return {"Looks like a record": "look like records already in the live file",
                    "No target population": "have no target population",
                    "Matches several live": "match several live records"}.get(next((k for k in ("Looks like a record", "No target population", "Matches several live") if r.startswith(k)), ""), r[:1].lower() + r[1:])
        held = d.get("held_reasons") or []
        held_txt = ("Records that look new but were kept out of the live file: " + "; ".join("%d %s" % (h["Records"], short(h["Reason"])) for h in held[:3]) +
                    ". Details just below.") if held else "New-looking records kept out of the live file because of a problem. None."
        kinds = ", ".join("%s %d" % (k, v) for k, v in sorted(d["not_admin_kinds"].items(), key=lambda kv: -kv[1]))
        tiles = [tile("Files in the folder", str(d["in_folder"]),
                      ("%d arrived and not read yet: run 'Inspect the submissions'." % len(d["not_inspected"])) if d["not_inspected"] else "Files sent by the countries. All of them have been read."),
                 tile("Not admin data", str(d["not_admin"]),
                      ("Files that are not coverage data (%s). Recognised and set aside; they add no record and are not counted as held back." % kinds) if d["not_admin"] else "Files that are not coverage data (LQAS, monitoring, AEFI, ...): none."),
                 tile("Admin data that cannot be read", str(d["blocked_admin"]),
                      "Coverage files that cannot be used (a key column is missing, for instance). The reason is in the Files table." if d["blocked_admin"] else "Coverage files that cannot be used (a key column missing, for instance): none."),
                 tile("Already in the live file", str(d["nothing_new"]), "Files whose records are all in the live file already, or tally sheets used only as a check. Nothing to add."),
                 tile("Waiting for a person", str(d["waiting"]),
                      "Files with something to add that no automatic rule can take yet. Someone has to accept or reject them. %s" %
                      (("Many are the same file sent more than once: %d distinct files, and one decision covers all the versions of a file (Decide)." % d["waiting_distinct"])
                       if d["waiting_distinct"] < d["waiting"] else "")),
                 tile("Taken by rules or accepted", str(d["by_rules"] + d["accepted"]),
                      ("%d file(s) taken by the automatic rules, %d accepted by a person. Their %d clean new records enter the live file at the next build." %
                       (d["by_rules"], d["accepted"], d["clean_new"])) +
                      ((" Already in the live file from a published build: %d file(s), %d records." % (d["added"], d["added_records"])) if d["added"] else "")),
                 tile("Records held back", str(d["held_back"]), held_txt),
                 tile("Pending admin data", str(d["pending"][0]) if d.get("pending") else "-",
                      ("Campaign rounds that started more than 15 days ago with no record in the live file; %d more may have been sent under another name." % d["pending"][1]) if d.get("pending") else "Run the inspection to compute."),
                 tile("Changed since inspected", str(len(d["changed"])), "Files replaced after they were read: inspect again to read the new version." if d["changed"] else "Files replaced after they were read. None.")]
        report = ui.download_button("s_report", "Download the full report (xlsx)", class_="btn-outline-secondary") if d.get("report") else ui.span()
        decide_card = ui.div(
            ui.h5("2  Decide"),
            ui.p("Four automatic rules already take what is safe (see the Rules tab): harmless findings only, findings the lookup confirms, the "
                 "same findings as a file a person accepted before, and the clean records of any file that is not in the wrong folder or "
                 "against the lookup's vaccine. Records that fail a check are held back with their reason. What is left is for you: open the report, "
                 "then accept or reject. A person's decision always wins over the rules. An accepted file goes into the next Build as new "
                 "records only; nothing that is already in the live file is changed. A blocked file cannot be accepted.", class_="note"),
            ui.input_select("s_file", "File or all the versions of a file",
                            choices={**{"grp:" + g: "ALL VERSIONS - " + v["label"] for g, v in d.get("groups", {}).items()},
                                     **{r["id"]: "%s  (%s, %s)" % (r["File"], r["Status"], r["Decision"]) for r in d["rows"]}}, width="100%"),
            ui.output_ui("s_why"),
            ui.output_ui("s_what"),
            ui.input_text("s_note", "Note (optional, kept in the ledger)", width="100%"),
            ui.input_action_button("s_accept", "Accept", class_="btn-who"),
            ui.input_action_button("s_reject", "Reject", class_="btn-outline-danger", style="margin-left:8px;"),
            class_="stepcard") if op else ui.div(ui.p("Only operators accept or reject a file.", class_="note"))
        with reactive.isolate():
            try:
                sel = input.subs_sub()
            except Exception:
                sel = None
        panes = ["What is new", "Held back", "Files", "Decide", "Feedback"]
        fb = feedback_card(d)
        return ui.div(
            ui.layout_columns(*tiles, col_widths=[4] * len(tiles)),
            ui.div(ui.h5("1  Inspect"),
                   ui.p("Reads every file of the submissions folder (the folder itself is never changed), says whether it is in the template "
                        "format or which of its columns could be mapped with certainty, checks every record and value against what the live file "
                        "and the lookup teach, corrects what has one safe answer, and compares with the live file. Nothing is published.",
                        class_="note"),
                   (ui.input_action_button("s_inspect", "Inspect the submissions", class_="btn-who") if op else ui.span("operators only", class_="note")),
                   ui.span(" "), report, class_="stepcard", style="margin-top:14px;"),
            ui.div(style="height:12px;"),
            ui.navset_pill(
                ui.nav_panel("What is new", news_card(d),
                             (ui.div(ui.h6("In the folder, not read yet", style="margin-top:14px;"), ui.output_data_frame("subs_new")) if d["not_inspected"] else ui.div())),
                ui.nav_panel("Held back", held_card(d) if (d.get("held_reasons") or d.get("held_closed")) else ui.p("No record is held back.", class_="note")),
                ui.nav_panel("Files", ui.p("Every file of the folder with what the inspection found. Use the boxes under the column names to filter "
                                           "(for example Not admin data = LQAS, or Status = blocked).", class_="note"),
                             ui.output_data_frame("subs_table")),
                ui.nav_panel("Decide", decide_card,
                             ui.p("The records of the accepted files are added by the next Build (or the whole cycle); the Check step shows how many. "
                                  "Files stay where they are and a ledger in the SharePoint folder of the app keeps every decision.", class_="note")),
                ui.nav_panel("Feedback", followup_card(d, op), fb if fb else ui.p("Nothing written yet: run the inspection.", class_="note")),
                id="subs_sub", selected=sel if sel in panes else None),
        )

    def held_card(d):
        """Why records are held back, in plain words, and the triage of the ones that look like live records (a person can close a group)."""
        h = d.get("held_reasons") or []
        closed = heldclose.closed_groups(get_ws())
        if not h and not closed:
            return ui.div()
        table = ui.tags.table(
            ui.tags.thead(ui.tags.tr(*[ui.tags.th(c) for c in ("Reason", "Records", "Countries")])),
            ui.tags.tbody(*[ui.tags.tr(ui.tags.td(r["Reason"]), ui.tags.td(str(r["Records"])), ui.tags.td(r["Countries"])) for r in h]),
            class_="table table-sm", style="width:100%;") if h else ui.p("No record is held back.", class_="note")
        why = ui.div(ui.h5("Records held back: why"),
                     ui.p("A record is held back when it looks new but should not go into the live file as it is. Nothing is lost: each one is listed with its "
                          "reason in the report and in the feedback to the country, so it can be corrected or confirmed and sent again.", class_="note"),
                     table, class_="stepcard", style="margin-top:14px;")
        return ui.div(why, triage_card(d, closed))

    def triage_card(d, closed):
        """The held records sorted by file and by how close they are to a live record; one click closes a group as 'duplicate, not added'."""
        gr = heldclose.groups(get_ws())
        if not gr and not closed:
            return ui.div()
        op = is_operator()
        ch = {"%s||%s" % (g["File"], g["Triage"]): "%s - %s (%d)" % (g["File"], g["Triage"], g["Records"]) for g in gr if not g["Triage"].startswith("Not sorted")}
        same = [g for g in gr if g["Triage"] == "Probably the same campaign re-sent"]
        if len(same) > 1:     # 1.7.3: one click for every file whose records are probably the same campaign sent again
            ch = dict([("%s||%s" % (heldclose.ALL_FILES, same[0]["Triage"]),
                        "ALL %d FILES - %s (%d records)" % (len(same), same[0]["Triage"], sum(g["Records"] for g in same)))] + list(ch.items()))
        form = ui.div(
            ui.input_select("hc_group", "Group to close", choices=ch, width="100%"),
            ui.input_text("hc_note", "Note (optional: why these are duplicates)", width="100%"),
            ui.input_action_button("hc_close", "Close as duplicate, not added", class_="btn-who"),
            (ui.span("  Closing changes nothing in the live file. The next inspection no longer holds these records.", class_="note"))) if op and ch else ui.div()
        reopen = ui.div(
            ui.h6("Closed by a person", style="margin-top:14px;"),
            ui.tags.ul(*[ui.tags.li("%s - %s: %d record(s), by %s on %s%s" % (g["File"], g["Triage"].lower(), g["Records"], g["Closed by"], g["On"],
                                                                              (" (" + g["Note"] + ")") if g["Note"] else "")) for g in closed]),
            ui.input_select("hc_closed", "Reopen a closed group", choices={g["id"]: "%s - %s" % (g["File"], g["Triage"]) for g in closed}, width="100%") if op else ui.div(),
            ui.input_action_button("hc_reopen", "Reopen", class_="btn-outline-secondary") if op else ui.div()) if closed else ui.div()
        return ui.div(ui.h5("Held records that look like live records: triage"),
                      ui.p("They are sorted by how close their figures are to the live record: 'Probably the same campaign re-sent' = target within 1% and children "
                           "vaccinated within 5%; 'Figures differ a lot' = target more than 25% or vaccinated more than 50% away (another campaign, or a correction); "
                           "'Needs a look' = everything else. The sorting only helps: nothing is closed unless a person closes it.", class_="note"),
                      ui.output_data_frame("subs_triage"), ui.div(style="height:8px;"), form, reopen, class_="stepcard", style="margin-top:14px;")

    @render.data_frame
    def subs_triage():
        subs()
        return render.DataGrid(pd.DataFrame(heldclose.groups(get_ws()), columns=["File", "Triage", "Records", "Countries"]), height="300px", width="100%", filters=True)

    @reactive.effect
    @reactive.event(input.hc_close)
    def _hc_close():
        v = input.hc_group()
        if not v or "||" not in v:
            ui.notification_show("Choose a group first.", type="warning")
            return
        f, t = v.split("||", 1)
        note = (input.hc_note() or "").strip()
        if f == heldclose.ALL_FILES:
            start("Close held records: all files (%s)" % t, pipelines.make_held_close_all(t, note))
        else:
            start("Close held records: %s (%s)" % (f, t), pipelines.make_held_close(f, t, note))

    @reactive.effect
    @reactive.event(input.hc_reopen)
    def _hc_reopen():
        g = input.hc_closed()
        if g:
            start("Reopen a closed group of held records", pipelines.make_held_reopen(g))

    def news_card(d):
        """What is new in the folder: the files that arrived since a chosen inspection, by country, with their records."""
        arr = d.get("arrivals", [])
        batches = sorted({a["First seen"] for a in arr if a["First seen"]}, reverse=True)
        if not batches:
            return ui.div()

        def label(b):
            n = [a for a in arr if a["First seen"] >= b]
            cs = sorted({a["Country"] for a in n})
            return "%s  -  %d file(s): %s" % (b, len(n), ", ".join(cs[:4]) + (" ..." if len(cs) > 4 else ""))
        waiting = d.get("not_inspected", [])
        return ui.div(
            ui.h5("What is new"),
            ui.p("Last inspection: %s. %s" % (d.get("last_inspected") or "-",
                 ("%d file(s) are in the folder and were not read yet (list at the bottom): inspect again." % len(waiting)) if waiting else
                 "Every file of the folder has been read."), class_="note"),
            ui.input_select("s_since", "Files that arrived since", choices={b: label(b) for b in batches}, selected=batches[0], width="100%"),
            ui.p("'Arrived' is the inspection that first saw the file; 'In folder (modified)' is the date of the file on SharePoint. "
                 "A changed version is a file of the same name that came back with other content.", class_="note"),
            ui.output_data_frame("subs_news_country"),
            ui.div(style="height:8px;"),
            ui.output_data_frame("subs_news_files"),
            class_="stepcard", style="margin-top:14px;")

    def _since_rows():
        d = subs() or {}
        try:
            b = input.s_since()
        except Exception:
            b = None
        return [a for a in d.get("arrivals", []) if b and a["First seen"] >= b]

    @render.data_frame
    def subs_news_country():
        rows = _since_rows()
        cols = ["Country", "Files", "Of which not admin data", "New records", "Clean new", "Held back"]
        if not rows:
            return render.DataGrid(pd.DataFrame(columns=cols), height="auto", width="100%")
        df = pd.DataFrame(rows)
        for c in ("New", "Clean new", "Held back"):
            df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0).astype(int)
        df["blocked"] = (df["Status"] == "blocked").astype(int)
        g = df.groupby("Country").agg(Files=("File", "count"), blocked=("blocked", "sum"), New=("New", "sum"), Clean=("Clean new", "sum"),
                                      Held=("Held back", "sum")).reset_index()
        g.columns = cols
        return render.DataGrid(g.sort_values(["New records", "Files"], ascending=False), height="260px", width="100%")

    @render.data_frame
    def subs_news_files():
        cols = ["First seen", "Country", "File", "Status", "Not admin data", "In folder (modified)", "Version", "Records read", "New", "Clean new", "Held back"]
        rows = _since_rows()
        return render.DataGrid(pd.DataFrame([{c: r[c] for c in cols} for r in rows], columns=cols), height="360px", width="100%")

    def followup_card(d, op):
        """Follow-up with the countries: what is open, what was sent and when, who answered. The app sends nothing."""
        countries = [r["Country"] for r in followup.table(get_ws())] if d.get("feedback") or d.get("pending_file") else []
        form = ui.div(
            ui.layout_columns(ui.input_select("fu_country", "Country", choices=countries),
                              ui.input_radio_buttons("fu_kind", "Record", choices={"sent": "Feedback sent", "answered": "Country answered", "note": "Note only"}, inline=True),
                              col_widths=[5, 7]),
            ui.input_text("fu_note", "Note (optional: who it was sent to, what was answered)", width="100%"),
            ui.input_action_button("fu_go", "Record", class_="btn-who")) if op and countries else ui.div()
        return ui.div(ui.h5("Follow-up with the countries"),
                      ui.p("One line per country: what is open (to correct or confirm, rounds not received), when the feedback was sent, and whether the country answered. "
                           "The app sends nothing: send the workbook yourself, then record it here so the whole team sees it. 'To send' comes first.", class_="note"),
                      ui.output_data_frame("subs_followup"), ui.div(style="height:8px;"), form, class_="stepcard", style="margin-bottom:14px;")

    @render.data_frame
    def lv_prov():
        subs()
        rows = provenance.table(get_ws())
        return render.DataGrid(pd.DataFrame(rows, columns=provenance.COLS), height="420px", width="100%", filters=True)

    @render.data_frame
    def subs_followup():
        subs()          # redraw when the submissions are read again (after a job)
        rows = followup.table(get_ws())
        return render.DataGrid(pd.DataFrame(rows), height="380px", width="100%", filters=True)

    @reactive.effect
    @reactive.event(input.fu_go)
    def _fu_go():
        c = input.fu_country()
        if not c:
            ui.notification_show("Choose a country first.", type="warning")
            return
        start("Record for %s: %s" % (c, input.fu_kind()), pipelines.make_followup(c, input.fu_kind(), (input.fu_note() or "").strip()))

    def feedback_card(d):
        """Downloads written by the last inspection: the summary, the pending admin data, and what each country has to correct or send."""
        btns = []
        if d.get("summary"):
            btns.append(ui.download_button("s_summary", "Summary (xlsx)", class_="btn-outline-secondary"))
        if d.get("pending_file"):
            btns.append(ui.download_button("s_pending", "Pending admin data (xlsx)", class_="btn-outline-secondary"))
        if d.get("feedback_all"):
            btns.append(ui.download_button("s_fb_all", "Feedback, all countries (xlsx)", class_="btn-outline-secondary"))
        country = ui.div()
        if d.get("feedback"):
            country = ui.div(ui.input_select("s_fb_file", "Workbook of one country, ready to send", choices=d["feedback"], width="100%"),
                             ui.download_button("s_fb_one", "Download it", class_="btn-who"))
        if not btns and not d.get("feedback"):
            return ui.div()
        return ui.div(ui.h5("3  Feedback to the countries and pending data"),
                      ui.p("Written by every inspection, in plain words: what each country has to correct, confirm or send again (records held back, "
                           "campaign names that differ, vaccine that differs from the lookup, sheets not read), and the rounds of the lookup whose admin data "
                           "were not received 15 days after their start (pending admin data). The francophone countries get a French sheet. "
                           "Sending the workbooks to the countries is a person's step; the app sends nothing.", class_="note"),
                      ui.div(*[ui.span(b, style="margin-right:8px;") for b in btns]), country, class_="stepcard", style="margin-top:14px;")

    @render.data_frame
    def subs_table():
        d = subs()
        cols = ["File", "Versions", "Not admin data", "Layout", "Status", "Decision", "Countries", "Records read", "New", "Clean new", "Held back", "Already there", "Other figures", "Several units",
                "Possible duplicates", "Also in another file", "Errors", "Warnings", "Left out", "Note"]
        rows = [{c: r[c] for c in cols} for r in (d or {}).get("rows", [])]
        return render.DataGrid(pd.DataFrame(rows, columns=cols), height="560px", width="100%", filters=True)

    def _sel_names(d, fid):
        """(file names, label) of the file or of every version of the file chosen in the Decide tab."""
        if not d or not fid:
            return [], ""
        if str(fid).startswith("grp:"):
            g = d.get("groups", {}).get(fid[4:])
            if not g:
                return [], ""
            return sorted({r["_name"] for r in d["rows"] if r["id"] in g["ids"]}), g["label"]
        row = next((r for r in d["rows"] if r["id"] == fid), None)
        return ([row["_name"]], row["File"]) if row else ([], "")

    def _preview_ui(p, compact=False):
        """The plain statement of what accepting does: what is added, what is not, what else changes, what is still open."""
        if p is None:
            return ui.div(ui.strong("No report to read yet: "), "run the inspection first, then the numbers of this file appear here.",
                          class_="note", style="margin:0 0 12px;")
        n = p["add"]
        if n:
            head = ui.div(ui.strong("If you accept: %s new record(s) are added to the live file" % format(n, ",")),
                          " (%s)." % ", ".join(p.get("countries", [])), style="font-size:1.05em;margin:0 0 6px;")
        else:
            head = ui.div(ui.strong("If you accept: nothing is added to the live file."), " This file has no new record that can be added.",
                          style="font-size:1.05em;margin:0 0 6px;color:#9a3412;")
        parts = [head]
        if p.get("situation"):
            parts += [ui.strong("What this submission is:"), ui.tags.ul(*[ui.tags.li(t) for t in p["situation"]], style="margin:2px 0 8px;")]
        if p.get("suggest"):
            col = {"Accept": "#166534", "Reject": "#9a3412", "Look first": "#a16207"}.get(p["suggest"][0], "#374151")
            parts.append(ui.div(ui.strong("Suggested: %s" % p["suggest"][0]), " - %s" % p["suggest"][1], style="margin:0 0 8px;color:%s;" % col))
        if p["campaigns"]:
            hdr = ["Country", "Campaign", "Round", "Vaccine", "Dates", "Records", "Districts", "In live"]
            rows = p["campaigns"][:12 if compact else 40]
            parts.append(ui.tags.table(
                ui.tags.thead(ui.tags.tr(*[ui.tags.th(h) for h in hdr])),
                ui.tags.tbody(*[ui.tags.tr(*[ui.tags.td(str(r[h])) for h in hdr]) for r in rows]),
                class_="table table-sm", style="font-size:.85em;margin:0 0 6px;"))
            if len(p["campaigns"]) > len(rows):
                parts.append(ui.p("... and %d more campaign round(s): see the report." % (len(p["campaigns"]) - len(rows)), class_="note"))
        no = []
        ig = p.get("ignored", {})
        if ig.get("same figures"):
            no.append("%s record(s) are already in the live file with the same figures: nothing changes." % format(ig["same figures"], ","))
        if ig.get("other figures"):
            no.append("%s record(s) are already in the live file with other figures: the live figures stay, the figures of this file are NOT used." % format(ig["other figures"], ","))
        if ig.get("possible duplicate"):
            no.append("%s record(s) look like a record already in the live file under another campaign name, round or date: not added." % format(ig["possible duplicate"], ","))
        if ig.get("several live records"):
            no.append("%s record(s) match several live records, none identical: not added." % format(ig["several live records"], ","))
        for h in p.get("held", []):
            no.append("%s record(s) held back: %s." % (format(h["Records"], ","), h["Reason"][0].lower() + h["Reason"][1:]))
        if no:
            parts += [ui.strong("Not added:"), ui.tags.ul(*[ui.tags.li(t) for t in no], style="margin:2px 0 8px;")]
        more = []
        ing = p.get("integrated")
        if ing:
            more.append("%s empty cell(s) of %s live record(s) are completed from this file (%s). No figure already in the live file is replaced." % (
                format(ing["cells"], ","), format(ing["records"], ","), ", ".join(ing["antigens"])))
        if p.get("interventions"):
            more.append("Other interventions found in the figures of this file: %s." % ", ".join("%s (%d records)" % (i["Intervention"], i["Records"]) for i in p["interventions"]))
        if more:
            parts += [ui.strong("Also:"), ui.tags.ul(*[ui.tags.li(t) for t in more], style="margin:2px 0 8px;")]
        if p.get("open_questions"):
            parts += [ui.strong("Still to look at:"), ui.tags.ul(*[ui.tags.li("%s: %s" % (q["Question"], q["Detail"])) for q in p["open_questions"][:6]], style="margin:2px 0 8px;")]
        parts.append(ui.p("Nothing is written until the next Build; the Build adds exactly this. Reject changes nothing.", class_="note"))
        return ui.div(*parts, style="border:1px solid #d1d5db;border-radius:6px;padding:10px 12px;margin:0 0 12px;background:#f9fafb;")

    @render.ui
    def s_what():
        d = subs()
        try:
            fid = input.s_file()
        except Exception:
            fid = None
        names, _ = _sel_names(d, fid)
        if not names:
            return ui.div()
        try:
            return _preview_ui(accept_preview.preview(get_ws(), names))
        except Exception as e:
            return ui.div(ui.strong("The numbers of this file could not be read from the report: "), str(e), class_="note", style="margin:0 0 12px;")

    @render.ui
    def s_why():
        d = subs()
        try:
            fid = input.s_file()
        except Exception:
            fid = None
        if fid and str(fid).startswith("grp:"):
            g = (d or {}).get("groups", {}).get(fid[4:])
            if not g:
                return ui.div()
            return ui.div(ui.strong("The same file, sent %d times: " % len(g["files"])), ui.tags.ul(*[ui.tags.li(f) for f in g["files"]]),
                          ui.span("Accept or Reject applies to every version. The records already added from one version are not added twice.", class_="note"),
                          style="margin:0 0 12px;")
        row = next((r for r in (d or {}).get("rows", []) if r["id"] == fid), None)
        if not row:
            return ui.div()
        return ui.div(ui.strong("What the inspection found: "), row["Why"] or "nothing to report", ui.br(),
                      ui.span("Layout: %s. Inspected %s." % (row["Layout"], row["Inspected"]), class_="note"), style="margin:0 0 12px;")

    @render.data_frame
    def subs_new():
        d = subs()
        return render.DataGrid(pd.DataFrame((d or {}).get("not_inspected", [])), height="260px")

    @render.download(filename="Submissions_report.xlsx")
    def s_report():
        p = get_ws().workspace / "submissions" / "Submissions_report.xlsx"
        yield p.read_bytes()

    @render.download(filename="Submissions_summary.xlsx")
    def s_summary():
        yield (get_ws().workspace / "submissions" / "Submissions_summary.xlsx").read_bytes()

    @render.download(filename="Pending_admin_data.xlsx")
    def s_pending():
        yield (get_ws().workspace / "submissions" / "Pending_admin_data.xlsx").read_bytes()

    @render.download(filename="Feedback_to_countries.xlsx")
    def s_fb_all():
        yield (get_ws().workspace / "submissions" / "Feedback_to_countries.xlsx").read_bytes()

    @render.download(filename=lambda: input.s_fb_file() or "Feedback.xlsx")
    def s_fb_one():
        name = Path(input.s_fb_file() or "").name            # a file name only, never a path
        yield (get_ws().workspace / "submissions" / "feedback_by_country" / name).read_bytes()

    # ---------------------------------------------------------------- files and feedback
    @reactive.calc
    def run_files():
        d = ov()
        v = input.f_run()
        if not d or not v:
            return []
        store = get_store()
        return sorted(c["name"] for c in store.list("runs/" + v) if not c["is_dir"])

    @reactive.effect
    def _upd_files():
        ui.update_select("f_file", choices=run_files())

    @render.download(filename=lambda: input.f_file() or "file")
    def f_dl():
        store, ws = get_store(), get_ws()
        dest = ws.root / "downloads" / input.f_run() / input.f_file()
        store.download("runs/%s/%s" % (input.f_run(), input.f_file()), dest)
        yield dest.read_bytes()

    @reactive.calc
    def fb_file():
        v = input.f_run()
        for n in run_files():
            if n.startswith("Feedback_suspicious_coverage"):
                return n
        return None

    @reactive.effect
    def _fb_countries():
        n = fb_file()
        if not n:
            ui.update_select("f_country", choices=[])
            return
        ws, store = get_ws(), get_store()
        dest = ws.root / "downloads" / input.f_run() / n
        if not dest.is_file():
            store.download("runs/%s/%s" % (input.f_run(), n), dest)
        ui.update_select("f_country", choices=explore.countries_in_feedback(dest))

    @render.download(filename=lambda: "Feedback_%s_%s.xlsx" % (input.f_country().replace(" ", "_"), input.f_run()))
    def f_fb():
        ws = get_ws()
        src = ws.root / "downloads" / input.f_run() / fb_file()
        out = ws.root / "downloads" / ("fb_%s.xlsx" % input.f_country().replace(" ", "_"))
        explore.feedback_for_country(src, input.f_country(), out)
        yield out.read_bytes()

    @reactive.calc
    def fix_file():
        for n in run_files():
            if n.startswith("Fix_list_by_country"):
                return n
        return None

    @render.download(filename=lambda: "Fix_list_%s_%s.xlsx" % (input.f_country().replace(" ", "_"), input.f_run()))
    def f_fix():
        ws, store = get_ws(), get_store()
        n = fix_file()
        if not n:
            raise RuntimeError("This build has no fix list (it was built before the fix list existed).")
        src = ws.root / "downloads" / input.f_run() / n
        if not src.is_file():
            store.download("runs/%s/%s" % (input.f_run(), n), src)
        out = ws.root / "downloads" / ("fix_%s.xlsx" % input.f_country().replace(" ", "_"))
        explore.feedback_for_country(src, input.f_country(), out)
        yield out.read_bytes()

    # ---------------------------------------------------------------- quick start guide
    @render.download(filename=lambda: guide.PDF_NAME)
    def g_pdf():
        pdf = Path(__file__).parent / "www" / guide.PDF_NAME
        if not pdf.is_file():
            raise RuntimeError("The PDF is not in this installation: run tools/make_quick_start_pdf.py.")
        yield pdf.read_bytes()

    @render.ui
    def guide_ui():
        www = Path(__file__).parent / "www"
        qr = None
        if config.PUBLIC_URL:
            try:
                import segno
                qr = segno.make(config.PUBLIC_URL, error="m").svg_data_uri(scale=6, border=1)
            except Exception:
                qr = None
        gis = ui.tags.img(src="afro_gis_logo.png", alt="AFRO GIS Centre", style="height:54px;margin-top:8px;") if (www / "afro_gis_logo.png").is_file() else None

        def card(title, *body):
            return ui.div(ui.h4(title), *body, class_="guide-card")

        def block(items):
            if all(isinstance(it, str) for it in items):
                return [ui.tags.ul(*[ui.tags.li(it) for it in items])]
            out, li = [], []
            for it in items:
                if isinstance(it, tuple):
                    li.append(ui.tags.li(ui.tags.b(it[0] + ": "), it[1]))
                else:
                    if li:
                        out.append(ui.tags.ul(*li))
                        li = []
                    out.append(ui.p(it))
            if li:
                out.append(ui.tags.ul(*li))
            return out
        head = ui.div(
            ui.div(ui.tags.img(src="https://www.who.int/ResourcePackages/WHO/assets/dist/images/logos/en/h-logo-blue.svg",
                               alt="World Health Organization", style="height:46px;", onerror="this.style.display='none'"),
                   ui.h3(guide.TITLE), ui.p(guide.SUBTITLE, class_="note")),
            ui.download_button("g_pdf", "Download PDF", class_="btn-who"), class_="guide-card guide-head")
        mobile = None
        if qr:
            mobile = card("Open the Operations Center on a mobile device",
                          ui.div(ui.tags.img(src=qr, class_="qr", alt="QR code of the Operations Center"),
                                 ui.div(ui.p(guide.MOBILE), gis), class_="guide-qr"))
        elif is_operator():
            mobile = card("Open the Operations Center on a mobile device",
                          ui.p("Set the variable OPS_PUBLIC_URL to the address of this app and a QR code appears here.", class_="note"))
        return ui.div(
            head,
            card("About the Operations Center", *[ui.p(t) for t in guide.ABOUT],
                 ui.tags.b("Key objectives"), ui.tags.ul(*[ui.tags.li(t) for t in guide.OBJECTIVES])),
            mobile,
            *[card(h, *block(items)) for h, items in guide.SECTIONS],
            card("Technical support", ui.p(guide.SUPPORT_TEXT, ui.br(),
                                           *[x for k, m in enumerate(guide.SUPPORT_EMAILS)
                                             for x in ((" | ",) if k else ()) + (ui.tags.a(m, href="mailto:" + m),)])),
            ui.p("WHO AFRO GIS Centre  |  version %s" % __version__, class_="note", style="text-align:center;"))

    # ---------------------------------------------------------------- rules, activity
    @render.code
    def rules_out():
        return rules_text() or "Loading ..."

    @render.data_frame
    def activity_table():
        d = ov()
        return render.DataGrid(pd.DataFrame(d["activity"] if d else []), height="520px")

    # ---------------------------------------------------------------- page
    @render.ui
    def main():
        u = user()
        if u is None:
            return login_view()
        sel = {"": ""}
        return ui.div(
            ui.div(ui.div(ui.h2("Administrative Data Operations Center"),
                          ui.div("WHO AFRO GIS Centre  -  v%s" % __version__, class_="sub")),
                   ui.div(ui.span("%s (%s)  " % (u["name"], u["role"]), class_="note"), ui.input_action_button("refresh", "Refresh", class_="btn-sm btn-outline-secondary"),
                          ui.input_action_button("logout", "Sign out", class_="btn-sm btn-outline-secondary", style="margin-left:6px;")),
                   class_="ops-head"),
            ui.navset_tab(
                ui.nav_panel("Home", ui.output_ui("overview_ui"),
                             ui.accordion(ui.accordion_panel("Quick start guide", ui.output_ui("guide_ui")), id="home_guide", open=False, class_="mt-3")),
                ui.nav_panel("Cycle", ui.navset_pill(
                    ui.nav_panel("Run", ui.output_ui("cycle_ui")),
                    ui.nav_panel("Submissions", ui.output_ui("subs_ui")),
                    ui.nav_panel("Lookup & wiring", ui.output_ui("wiring_ui")),
                    ui.nav_panel("Files & feedback",
                             ui.layout_columns(
                                 ui.div(ui.h5("Files of a build"), ui.input_select("f_run", "Build", choices=[""]),
                                        ui.input_select("f_file", "File", choices=[]),
                                        ui.download_button("f_dl", "Download", class_="btn-who"), class_="stepcard"),
                                 ui.div(ui.h5("Feedback and fix list for one country"), ui.p("The feedback workbook (coverage to confirm) and the fix list (records to correct at the source) of the chosen build, reduced to one country.", class_="note"),
                                        ui.input_select("f_country", "Country", choices=[]),
                                        ui.download_button("f_fb", "Download the feedback", class_="btn-who"),
                                        ui.download_button("f_fix", "Download the fix list", class_="btn-who", style="margin-left:8px;"), class_="stepcard"),
                                 col_widths=[6, 6])),
                    id="tabs_cycle")),
                ui.nav_panel("Pending admin data",
                             ui.p("Rounds of the scope that have started and whose admin data are not complete in the live file: the same definition as the executive review "
                                  "(a district counts when it has no admin record with a vaccinated figure; rounds on hold are left out). Due = the round started more than 14 days ago, "
                                  "Not due = within 14 days; a round still incomplete after 90 days is 'Old: confirm closed'. Read from the last inspection; "
                                  "'Refresh the pending list' rebuilds it from the newest live file. Nothing is sent to the countries.",
                                  class_="note"),
                             ui.layout_columns(
                                 ui.input_select("p_country", "Country", choices=["All"], width="100%"),
                                 ui.input_select("p_status", "Status", choices=["All"] + wiring_view.REVIEW_STATUSES, width="100%"),
                                 ui.input_select("p_year", "Year of the start date", choices=["All"], width="100%"),
                                 ui.input_select("p_month", "Month", choices=["All"] + MONTHS, width="100%"),
                                 ui.input_numeric("p_last", "Last X months (0 = all)", 0, min=0, max=120, width="100%"),
                                 col_widths=[2, 3, 2, 2, 3]),
                             ui.output_ui("pend_tiles"),
                             ui.output_data_frame("p_view"),
                             ui.output_ui("p_note"),
                             ui.div(ui.input_action_button("p_refresh", "Refresh the pending list", class_="btn-who"),
                                    ui.download_button("p_dl_view", "Download this view (xlsx)", class_="btn-outline-secondary", style="margin-left:8px;"),
                                    ui.download_button("p_dl", "All sheets (xlsx)", class_="btn-outline-secondary", style="margin-left:8px;"),
                                    style="margin:10px 0 14px;"),
                             ui.accordion(
                                 ui.accordion_panel("Other lists (pending now, to check, resolved, closed, older rounds, lookup issues ...)",
                                                    ui.input_select("p_sheet", "Show", choices=PEND_SHEETS, selected="Pending_review", width="100%"),
                                                    ui.output_data_frame("p_table")),
                                 ui.accordion_panel("By country", ui.output_data_frame("p_bycountry")),
                                 ui.accordion_panel("Close a round",
                                                    ui.p("A round that did not take place, or whose data are not expected, can be closed: it leaves this list and the country "
                                                         "feedback. The decision is kept in the SharePoint folder. Operators only.", class_="note"),
                                                    ui.input_select("w_round", "Round (from the list above)", choices={}, width="100%"),
                                                    ui.input_text("w_note", "Why (kept with the decision)", width="100%"),
                                                    ui.input_action_button("w_close", "Close this round", class_="btn-outline-danger")),
                                 id="p_more", open=False, class_="mt-3")),
                ui.nav_panel("Live data",
                             ui.p("The live file (the newest backup, or another source): see every record and column, drill down, filter, chart and download. "
                                  "Nothing is changed.", class_="note"),
                             ui.layout_columns(
                                 ui.input_select("lv_source", "Source", choices={"live": "live file (newest backup)"}, width="100%"),
                                 ui.div(ui.input_action_button("lv_load", "Load / reload the data", class_="btn-who"), style="margin-top:32px;"),
                                 ui.output_ui("lv_status"),
                                 col_widths=[4, 3, 5]),
                             ui.navset_pill(
                                 ui.nav_panel("Live file",
                                              ui.p("The whole file: scroll down and sideways (main columns, or all of them, or the ones you choose). The search finds a place or a "
                                                   "campaign; the downloads have every row and every column.", class_="note"),
                                              ui.layout_columns(
                                                  ui.input_text("lv_qtext", "Search (country, province, district, response, vaccine, round)", width="100%"),
                                                  ui.div(ui.input_action_button("lv_q_go", "Search", class_="btn-who"),
                                                         ui.input_action_button("lv_q_clear", "Clear", class_="btn-outline-secondary", style="margin-left:8px;"),
                                                         style="margin-top:32px;"),
                                                  ui.input_select("lv_cols", "Columns", choices={"main": "Main columns", "all": "All columns"}, width="100%"),
                                                  col_widths=[6, 3, 3]),
                                              ui.input_selectize("lv_colpick", "Or choose the columns to show (empty: the choice above)", choices=[], multiple=True,
                                                                 width="100%", options={"placeholder": "Main or all columns"}),
                                              ui.output_ui("lv_v_info"),
                                              ui.output_data_frame("lv_v_grid"),
                                              ui.div(ui.download_button("lv_v_csv", "Download the whole file or the search result (csv)", class_="btn-outline-secondary"),
                                                     ui.download_button("lv_v_xlsx", "Download the whole file or the search result (xlsx)", class_="btn-outline-secondary", style="margin-left:8px;"),
                                                     ui.span("  every column; the xlsx of the whole file takes a minute or two", class_="note", style="margin-left:8px;"),
                                                     style="margin:10px 0;")),
                                 ui.nav_panel("Drill-down",
                                              ui.p("The whole live file, whatever the filters say: click a country, then a province, then a district to see its records.", class_="note"),
                                              ui.output_ui("lv_dd_path"),
                                              ui.div(ui.input_action_button("lv_dd_back", "Back one level", class_="btn-outline-secondary"),
                                                     ui.input_action_button("lv_dd_top", "Start again", class_="btn-outline-secondary", style="margin-left:8px;"),
                                                     ui.download_button("lv_dd_dl", "Download this table (csv)", class_="btn-outline-secondary", style="margin-left:8px;"),
                                                     style="margin:6px 0 10px;"),
                                              ui.output_data_frame("lv_dd_table")),
                                 ui.nav_panel("Filters & charts",
                                              ui.p("These filters apply to the tiles, the charts and the filtered records below; the Live file and the Drill-down always show the whole file.", class_="note"),
                                              ui.layout_columns(
                                                  ui.input_selectize("lv_country", "Country", choices=[], multiple=True, width="100%", options={"placeholder": "All"}),
                                                  ui.input_selectize("lv_province", "Province", choices=[], multiple=True, width="100%", options={"placeholder": "All"}),
                                                  ui.input_selectize("lv_district", "District", choices=[], multiple=True, width="100%", options={"placeholder": "All"}),
                                                  col_widths=[4, 4, 4]),
                                              ui.layout_columns(
                                                  ui.input_selectize("lv_response", "Response (campaign)", choices=[], multiple=True, width="100%", options={"placeholder": "All"}),
                                                  ui.input_selectize("lv_vaccine", "Vaccine", choices=[], multiple=True, width="100%", options={"placeholder": "All"}),
                                                  ui.input_selectize("lv_round", "Round", choices=[], multiple=True, width="100%", options={"placeholder": "All"}),
                                                  col_widths=[5, 4, 3]),
                                              ui.layout_columns(
                                                  ui.input_select("lv_year", "Year of the start date", choices=["All"], width="100%"),
                                                  ui.input_select("lv_month", "Month", choices=["All"] + MONTHS, width="100%"),
                                                  ui.input_numeric("lv_last", "Last X months (0 = all)", 0, min=0, max=240, width="100%"),
                                                  ui.div(ui.input_action_button("lv_reset", "Clear the filters", class_="btn-outline-secondary"), style="margin-top:32px;"),
                                                  col_widths=[3, 3, 3, 3]),
                                              ui.output_ui("lv_tiles"),
                                              ui.layout_columns(
                                                  ui.input_select("lv_measure", "Measure (country, time and third chart)", choices=livedata.MEASURES, width="100%"),
                                                  ui.input_select("lv_tgrp", "Time: by", choices={"year": "year", "month": "month"}, width="100%"),
                                                  ui.input_select("lv_by", "Third chart: by", choices={"vaccine": "vaccine", "response": "response (campaign)", "round": "round"}, width="100%"),
                                                  col_widths=[5, 3, 4]),
                                              ui.h5("By country"), ui.output_ui("lv_ch_country"),
                                              ui.h5("Over time (start date)"), ui.output_ui("lv_ch_time"),
                                              ui.h5("By vaccine, response or round"), ui.output_ui("lv_ch_by"),
                                              ui.h5("Districts reaching 95% or more"),
                                              ui.p("The share of district-rounds (a district in a campaign round) whose polio coverage, doses given divided by the target "
                                                   "(PopPolio), is 95% or more. A district-round with no target is left out of the share and counted in the table.", class_="note"),
                                              ui.input_select("lv_covby", "By", choices={"country": "country", "year": "year", "vaccine": "vaccine", "response": "response (campaign)", "round": "round"}, width="300px"),
                                              ui.output_ui("lv_ch_cov"), ui.output_data_frame("lv_cov_table"),
                                              ui.h5("Filtered records", style="margin-top:14px;"),
                                              ui.output_ui("lv_count"),
                                              ui.div(ui.download_button("lv_dl_csv", "Download the filtered records (csv)", class_="btn-outline-secondary"),
                                                     ui.download_button("lv_dl_xlsx", "Download the filtered records (xlsx)", class_="btn-outline-secondary", style="margin-left:8px;"),
                                                     ui.span("  every column of the live file", class_="note", style="margin-left:8px;"),
                                                     style="margin:6px 0 10px;"),
                                              ui.output_data_frame("lv_table")),
                                 ui.nav_panel("Where records came from",
                                              ui.p("The records that entered the live file from the countries' submissions: the file they came from, the build that added them and "
                                                   "when it was published. A build made before this list existed shows its files only. The record-by-record list of a build is in "
                                                   "its run folder (records_added_from_submissions_vNN.csv).", class_="note"),
                                              ui.output_data_frame("lv_prov")),
                                 id="tabs_live")),
                ui.nav_panel("Explore & quality", ui.navset_pill(
                ui.nav_panel("Find records",
                             ui.layout_columns(
                                 ui.input_select("x_source", "Source", choices={"live": "live file"}),
                                 ui.input_text("x_country", "Country"), ui.input_text("x_province", "Province"),
                                 ui.input_text("x_district", "District"), col_widths=[3, 3, 3, 3]),
                             ui.layout_columns(
                                 ui.input_text("x_response", "Response (campaign name)"), ui.input_text("x_vaccine", "Vaccine type"),
                                 ui.input_text("x_round", "Round (e.g. Rnd1)"), ui.input_text("x_date", "Date starts with (2026-04)"),
                                 col_widths=[3, 3, 3, 3]),
                             ui.input_action_button("x_go", "Search", class_="btn-who"),
                             ui.download_button("x_csv", "Download the result", class_="btn-outline-secondary", style="margin-left:8px;"),
                             ui.output_ui("x_count"), ui.output_data_frame("x_table")),
                ui.nav_panel("Quality & compare",
                             ui.layout_columns(
                                 ui.div(ui.h5("Inspect a version"), ui.p("Portal quality checks, stray characters, wrong-country Responses and the campaign rounds against the lookup.", class_="note"),
                                        ui.input_select("q_source", "Source", choices={"live": "live file"}),
                                        ui.input_text("q_country", "Country (optional)"),
                                        ui.input_action_button("q_inspect", "Inspect", class_="btn-who"), class_="stepcard"),
                                 ui.div(ui.h5("Find duplicates"), ui.p("The records entered twice (same names, same population and results), with the one a fix would keep and the one it would remove. Changes nothing.", class_="note"),
                                        ui.input_select("d_source", "Source", choices={"live": "live file"}),
                                        ui.input_text("d_country", "Country (optional)"),
                                        ui.input_action_button("q_dups", "Find duplicates", class_="btn-who"), class_="stepcard"),
                                 ui.div(ui.h5("Compare two versions"), ui.p("What changed between two builds or backups, column by column.", class_="note"),
                                        ui.layout_columns(ui.input_select("q_a", "A", choices={"live": "live file"}), ui.input_select("q_b", "B", choices={"live": "live file"})),
                                        ui.input_action_button("q_compare", "Compare", class_="btn-who"), class_="stepcard"),
                                 col_widths=[4, 4, 4]),
                             ui.p("The result appears in the job log below.", class_="note")),
                    id="tabs_explore")),
                ui.nav_panel("Rules & activity", ui.navset_pill(
                    ui.nav_panel("Rules", ui.output_code("rules_out")),
                    ui.nav_panel("Activity", ui.output_data_frame("activity_table")), id="tabs_ref")),
                id="tabs", selected="Home"),
            ui.hr(),
            ui.div(ui.strong("Job log  "), ui.output_ui("job_badge"), style="margin-bottom:6px;"),
            ui.tags.div(ui.output_code("console"), class_="consolewrap"),
        )


app = App(app_ui, server, static_assets=Path(__file__).parent / "www")
