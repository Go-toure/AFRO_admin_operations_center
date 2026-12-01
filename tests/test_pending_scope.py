"""Tests of the pending admin data list (the executive review's definition: districts of the scope with no admin record, Due / Not due), on small invented data.

Run:  python -m unittest discover -s tests -v"""
import importlib.util
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402

from opscenter import wiring_view  # noqa: E402

_spec = importlib.util.spec_from_file_location("coadmin_submissions_t", Path(__file__).resolve().parent.parent / "engine" / "submissions.py")
sm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sm)

TODAY = pd.Timestamp("2026-12-01")


def d(days_ago):
    return (TODAY - pd.Timedelta(days=days_ago)).strftime("%Y-%m-%d")


def scope_rows(country, camp, rnd, start, districts, hold=False, test=False):
    """districts: list of (name, geo_code or '')."""
    return [{"country": country, "province": "P1", "district": n, "response": camp, "vaccine.type": "nOPV2", "roundNumber": rnd, "round_start_date": start,
             "geo_code": g, "round_on_hold": str(hold), "campaign_on_hold": "False", "is_test": str(test)} for n, g in districts]


def live_rows(country, camp, rnd, date, districts, vacc="100"):
    return [{"Country": country, "Response": camp, "Round_Add": rnd, "SIA_date": date, "District": n, "geo_code": g, "TotalNbrVaccPolio": vacc} for n, g in districts]


class PendingScopeTests(unittest.TestCase):
    def run_it(self, scope, live, legacy=None):
        return sm.pending_scope(pd.DataFrame(live), pd.DataFrame(scope), legacy=legacy, today=TODAY)

    def row(self, res, camp, rnd):
        r = res["Pending_review"]
        r = r[(r["Campaign"] == camp) & (r["Round"] == rnd)]
        self.assertEqual(len(r), 1, "%s %s: %d rows" % (camp, rnd, len(r)))
        return r.iloc[0]

    def test_due_and_not_due(self):
        scope = (scope_rows("ANGOLA", "ANG-1", "Rnd1", d(30), [("A", "G1"), ("B", "G2"), ("C", "G3")]) +
                 scope_rows("ANGOLA", "ANG-1", "Rnd2", d(5), [("A", "G1"), ("B", "G2")]) +
                 scope_rows("ANGOLA", "ANG-1", "Rnd3", d(14), [("A", "G1")]))
        live = live_rows("ANGOLA", "ANG-1", "Rnd1", d(29), [("A", "G1"), ("B", "G2")])
        res = self.run_it(scope, live)
        r1 = self.row(res, "ANG-1", "Rnd1")
        self.assertEqual((r1["Status"], r1["Districts_pending"], r1["Districts_reported"], r1["Detail"]), ("Due", 1, 2, "Partly received"))
        r2 = self.row(res, "ANG-1", "Rnd2")
        self.assertEqual((r2["Status"], r2["Detail"], r2["Days_to_due"]), ("Not due", "Not yet received", 9))
        self.assertEqual(self.row(res, "ANG-1", "Rnd3")["Status"], "Not due")        # exactly 14 days: within the reporting period
        self.assertEqual(list(res["Pending_districts"].query("Round == 'Rnd1'")["District"]), ["C"])

    def test_district_listed_twice_counts_once(self):
        # the scope lists a district under its old and its new name with the same geo_code (Cela / Waku Kungo): one district
        scope = scope_rows("ANGOLA", "ANG-1", "Rnd1", d(20), [("CELA", "G9"), ("WAKU KUNGO", "G9"), ("B", "G2")])
        live = live_rows("ANGOLA", "ANG-1", "Rnd1", d(19), [("WAKU KUNGO", "G9"), ("B", "G2")])
        self.assertEqual(len(self.run_it(scope, live)["Pending_review"]), 0)

    def test_short_name_without_geo_code_is_a_duplicate(self):
        scope = scope_rows("ANGOLA", "ANG-1", "Rnd1", d(20), [("JAMBA MINEIRA", "G7"), ("JAMBA", ""), ("B", "G2")])
        live = live_rows("ANGOLA", "ANG-1", "Rnd1", d(19), [("JAMBA MINEIRA", "G7"), ("B", "G2")])
        self.assertEqual(len(self.run_it(scope, live)["Pending_review"]), 0)

    def test_record_without_vaccinated_figure_is_pending(self):
        scope = scope_rows("ANGOLA", "ANG-1", "Rnd1", d(20), [("A", "G1"), ("B", "G2")])
        live = live_rows("ANGOLA", "ANG-1", "Rnd1", d(19), [("A", "G1")]) + live_rows("ANGOLA", "ANG-1", "Rnd1", d(19), [("B", "G2")], vacc="")
        self.assertEqual(self.row(self.run_it(scope, live), "ANG-1", "Rnd1")["Districts_pending"], 1)

    def test_hold_and_test_rounds(self):
        scope = (scope_rows("NIGERIA", "NIE-H", "Rnd1", d(30), [("A", "G1")], hold=True) + scope_rows("NIGERIA", "NIE-T", "Rnd1", d(30), [("A", "G1")], test=True) +
                 scope_rows("NIGERIA", "NIE-K", "Rnd1", d(30), [("A", "G1"), ("B", "G2")], hold=True))
        live = live_rows("NIGERIA", "NIE-K", "Rnd1", d(29), [("A", "G1")])
        res = self.run_it(scope, live)
        self.assertEqual(sorted(res["Held_not_pending"]["Campaign"]), ["NIE-H", "NIE-T"])       # no data and on hold: not implemented, not pending
        self.assertEqual(self.row(res, "NIE-K", "Rnd1")["Status"], "Due")                       # on hold but it has data: it took place

    def test_old_rounds(self):
        scope = (scope_rows("CHAD", "CHD-O", "Rnd1", d(200), [("A", "G1"), ("B", "G2")]) + scope_rows("CHAD", "CHD-P", "Rnd1", d(200), [("A", "G1"), ("B", "G2")]))
        live = live_rows("CHAD", "CHD-P", "Rnd1", d(199), [("A", "G1")])
        res = self.run_it(scope, live)
        self.assertEqual(self.row(res, "CHD-O", "Rnd1")["Status"], "Old: confirm closed")
        self.assertNotIn("CHD-P", set(res["Pending_review"]["Campaign"]))                      # partly received and old: reference sheet only
        self.assertEqual(list(res["Older_partial"]["Campaign"]), ["CHD-P"])

    def test_closed_round_is_left_out(self):
        scope = scope_rows("CHAD", "CHD-O", "Rnd1", d(200), [("A", "G1")])
        res = self.run_it(scope, live_rows("CHAD", "CHD-X", "Rnd1", d(1), [("Z", "G9")]), legacy={"Closed": pd.DataFrame({"Round": ["CHAD|CHD-O|Rnd1"]})})
        self.assertEqual(len(res["Pending_review"]), 0)

    def test_data_under_another_campaign_code(self):
        scope = scope_rows("TOGO", "TOG-1", "Rnd1", d(20), [("A", "G1"), ("B", "G2"), ("C", "G3")])
        live = live_rows("TOGO", "TOG-OTHER", "Rnd1", d(18), [("A", "G1"), ("B", "G2"), ("C", "G3")])
        self.assertEqual(len(self.run_it(scope, live)["Pending_review"]), 0)                    # an integrated campaign: the records count for the round

    def test_future_round_and_before_since_are_not_listed(self):
        scope = scope_rows("TOGO", "TOG-F", "Rnd1", d(-10), [("A", "G1")]) + scope_rows("TOGO", "TOG-OLD", "Rnd1", "2024-06-01", [("A", "G1")])
        self.assertEqual(len(self.run_it(scope, live_rows("TOGO", "X", "Rnd1", d(1), [("Z", "G9")]))["Pending_review"]), 0)

    def test_lookup_rounds_the_scope_does_not_have(self):
        scope = scope_rows("TOGO", "TOG-1", "Rnd1", d(20), [("A", "G1")])
        live = live_rows("TOGO", "TOG-1", "Rnd1", d(19), [("A", "G1")])
        cols = ["Country", "Campaign", "Round", "Vaccines", "Planned_start", "Live_file", "Status", "Next_step"]
        legacy = {"Pending_now": pd.DataFrame([["CHAD", "CHD-NEW", "Rnd1", "nOPV2", d(30), "", "Pending", ""], ["MALI", "MAL-OLD", "Rnd1", "nOPV2", d(400), "", "Pending", ""],
                                               ["TOGO", "TOG-1", "Rnd1", "nOPV2", d(30), "", "Pending", ""]], columns=cols),
                  "Received_not_in_live": pd.DataFrame([["BENIN", "BEN-1", "Rnd1", "nOPV2", d(220), "", "Received, not in the live file yet", "next build"]], columns=cols)}
        res = self.run_it(scope, live, legacy)
        r = res["Pending_review"].set_index("Campaign")["Status"].to_dict()
        self.assertEqual(r, {"CHD-NEW": "Not in scope yet", "MAL-OLD": "Old: confirm closed", "BEN-1": "Received, not in live"})   # TOG-1 is in the scope and complete: not listed

    def test_empty_inputs(self):
        res = sm.pending_scope(None, None, today=TODAY)
        self.assertEqual(len(res["Pending_review"]), 0)
        res = sm.pending_scope(pd.DataFrame(), pd.DataFrame(), today=TODAY)
        self.assertEqual(len(res["Pending_review"]), 0)


class PendingViewTests(unittest.TestCase):
    def test_view_from_the_review_list(self):
        scope = scope_rows("ANGOLA", "ANG-1", "Rnd1", d(30), [("A", "G1"), ("B", "G2")]) + scope_rows("ANGOLA", "ANG-1", "Rnd2", d(5), [("A", "G1")])
        res = sm.pending_scope(pd.DataFrame(live_rows("ANGOLA", "ANG-1", "Rnd1", d(29), [("A", "G1")])), pd.DataFrame(scope), today=TODAY)
        v = wiring_view.pending_view(res, {})
        self.assertEqual(list(v["Status"]), ["Not due", "Due"])
        due = v[v["Status"] == "Due"].iloc[0]
        self.assertEqual((due["Districts pending"], due["Round"], due["Delay (days past due)"]), ("1 of 2", "Rnd1", 16))
        self.assertTrue(set(wiring_view.GRID_COLUMNS) <= set(v.columns))

    def test_old_pending_file_still_reads(self):
        pa = {"Pending_now": pd.DataFrame([{"Country": "CHAD", "Campaign": "CHD-1", "Round": "Rnd1", "Planned_start": d(40), "Days_since_start": 40, "Days_overdue": 25,
                                            "Vaccines": "nOPV2", "Live_file": "", "Next_step": ""}])}
        v = wiring_view.pending_view(pa, {})
        self.assertEqual(list(v["Status"]), ["Pending"])


if __name__ == "__main__":
    unittest.main()
