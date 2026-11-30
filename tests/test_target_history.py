"""A district line with no target is estimated from the district's history; a facility line with no target is not an Error when its district has
one (author: Gorgui Ba Toure)."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "engine"))
import add_coadmin_columns as b          # noqa: E402
import submissions as sm                 # noqa: E402


def live():
    return pd.DataFrame({"Country": ["MADAGASCAR"] * 4, "District": ["AMBATOLAMPY"] * 4,
                         "SIA_date": ["2023-05-16", "2023-07-25", "2024-05-14", "2024-07-09"],
                         "PopPolio": ["60000", "61000", "62000", "64000"]})


def ctx(lv=None):
    return SimpleNamespace(builder=b, live=live() if lv is None else lv)


def frame(rows):
    P = pd.DataFrame(rows, columns=["Country", "District", "Admin_3", "SIA_date", "Round_Add", "Response", "PopPolio", "TotalNbrVaccPolio"])
    P["_src_row"] = range(2, len(P) + 2)
    P["_sheet"] = None
    return P


class Estimate(unittest.TestCase):
    def test_district_line_takes_the_median_of_three_campaigns(self):
        P = frame([["MADAGASCAR", "AMBATOLAMPY", None, "2026-10-05", "Rnd2", "R", None, 61000]])
        n = sm.Notes()
        out = sm.estimate_missing_target(P, ctx(), n)
        self.assertEqual(P.at[0, "PopPolio"], 62000)        # median of 61000, 62000, 64000
        self.assertEqual(len(out), 1)

    def test_implausible_coverage_is_not_estimated(self):
        P = frame([["MADAGASCAR", "AMBATOLAMPY", None, "2026-10-05", "Rnd2", "R", None, 400000]])
        sm.estimate_missing_target(P, ctx(), sm.Notes())
        self.assertTrue(pd.isna(P.at[0, "PopPolio"]))

    def test_facility_line_is_not_estimated(self):
        P = frame([["MADAGASCAR", "AMBATOLAMPY", "CSB1 X", "2026-10-05", "Rnd2", "R", None, 500]])
        sm.estimate_missing_target(P, ctx(), sm.Notes())
        self.assertTrue(pd.isna(P.at[0, "PopPolio"]))

    def test_district_without_history_is_not_estimated(self):
        P = frame([["MADAGASCAR", "UNKNOWN", None, "2026-10-05", "Rnd2", "R", None, 5000]])
        sm.estimate_missing_target(P, ctx(), sm.Notes())
        self.assertTrue(pd.isna(P.at[0, "PopPolio"]))


class Downgrade(unittest.TestCase):
    def issues(self, rows):
        return pd.DataFrame({"severity": "Error", "check": "target_missing", "message": "m", "Excel_row": rows})

    def test_facility_with_district_target_is_a_warning(self):
        P = frame([["MADAGASCAR", "D", "CSB1", "2026-10-05", "Rnd2", "R", 500, 480], ["MADAGASCAR", "D", "CHRD2", "2026-10-05", "Rnd2", "R", 0, 39]])
        P.index = ["a", "b"]
        keep, sm.rowref = sm.rowref, (lambda P_, i: i)
        try:
            out = sm.downgrade_facility_targets(P, self.issues(["b"]))
        finally:
            sm.rowref = keep
        self.assertEqual(out["severity"].tolist(), ["Warning"])

    def test_district_without_any_target_stays_an_error(self):
        P = frame([["MADAGASCAR", "D", "CHRD2", "2026-10-05", "Rnd2", "R", 0, 39]])
        P.index = ["a"]
        keep, sm.rowref = sm.rowref, (lambda P_, i: i)
        try:
            out = sm.downgrade_facility_targets(P, self.issues(["a"]))
        finally:
            sm.rowref = keep
        self.assertEqual(out["severity"].tolist(), ["Error"])


if __name__ == "__main__":
    unittest.main()


class TotalPopulation(unittest.TestCase):
    def frame(self, tp, pop, vacc):
        P = pd.DataFrame({"TotPop": [tp], "PopPolio": [pop], "TotalNbrVaccPolio": [vacc]})
        P["_src_row"], P["_sheet"] = 2, None
        return P

    def test_empty_total_population(self):
        P = self.frame(None, None, 1000)
        self.assertEqual(sm.fill_missing_total_pop(P, sm.Notes()), 1)
        self.assertEqual((P.at[0, "TotPop"], P.at[0, "PopPolio"]), (5000, 1000))

    def test_zero_total_population(self):
        P = self.frame(0, 0, 200)
        sm.fill_missing_total_pop(P, sm.Notes())
        self.assertEqual((P.at[0, "TotPop"], P.at[0, "PopPolio"]), (1000, 200))

    def test_a_target_the_file_gives_is_kept(self):
        P = self.frame(None, 900, 1000)
        sm.fill_missing_total_pop(P, sm.Notes())
        self.assertEqual((P.at[0, "TotPop"], P.at[0, "PopPolio"]), (5000, 900))

    def test_a_total_population_the_file_gives_is_kept(self):
        P = self.frame(7000, None, 1000)
        self.assertEqual(sm.fill_missing_total_pop(P, sm.Notes()), 0)
        self.assertEqual(P.at[0, "TotPop"], 7000)

    def test_nothing_vaccinated_nothing_filled(self):
        P = self.frame(None, None, 0)
        self.assertEqual(sm.fill_missing_total_pop(P, sm.Notes()), 0)


class BuildTotalPopulationRule(unittest.TestCase):
    """The same rule for the live data, in the build (add_coadmin_columns.total_pop_rule)."""

    def test_cells(self):
        d = pd.DataFrame({"TotPop": [None, 0, 7000, None], "PopPolio": [None, 500, None, 900], "TotalNbrVaccPolio": [1000, 200, 50, 0]})
        out = b.total_pop_rule(d)
        self.assertEqual([(i, c, n) for i, c, _, n in out], [(0, "TotPop", 5000), (0, "PopPolio", 1000), (1, "TotPop", 1000)])

    def test_once_filled_nothing_more_to_do(self):
        d = pd.DataFrame({"TotPop": [None], "PopPolio": [None], "TotalNbrVaccPolio": [1000]})
        for i, c, _, n in b.total_pop_rule(d):
            d.at[i, c] = n
        self.assertEqual(b.total_pop_rule(d), [])
