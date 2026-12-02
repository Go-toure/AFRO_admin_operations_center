"""Tests of the per-country reuse of the inspection results (one publish for one country does not make the files of the others be read again).

prepare_file (the real reading) is replaced by a counter, so only the reuse logic is tested.
Run:  python -m unittest discover -s tests -v"""
import sys
import tempfile
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "engine"))

import pandas as pd  # noqa: E402

import submissions as sm  # noqa: E402


class FakeBuilder(types.ModuleType):
    def __init__(self, path):
        super().__init__("fake_builder")
        self.__file__ = str(path)

    @staticmethod
    def _qcountry(x):
        return str(x).strip().upper()

    @staticmethod
    def _lkc(x):
        return str(x).strip().upper()


class PerCountryReuse(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.folder = self.tmp / "in"
        for c, files in (("ALGERIA", ("a.xlsx", "b.xlsx")), ("CHAD", ("c.xlsx",))):
            (self.folder / c).mkdir(parents=True)
            for f in files:
                (self.folder / c / f).write_bytes(("file " + f).encode())
        self.out = self.tmp / "out"
        (self.tmp / "fake_builder.py").write_text("x = 1", encoding="utf-8")
        self.live = pd.DataFrame({"Country": ["ALGERIA", "ALGERIA", "CHAD", "CHAD"], "District": ["d1", "d2", "d3", "d4"], "v": ["1", "1", "1", "1"]})
        self.lookup = pd.DataFrame({"_ck": ["ALGERIA", "CHAD"], "r": ["1", "2"]})
        self.ctx = types.SimpleNamespace(builder=FakeBuilder(self.tmp / "fake_builder.py"), live=self.live, lookup=self.lookup, geo=None)
        self.calls = []
        self.new = 2
        self.dates = ["2026-11-01", "2026-11-02"]
        self.orig = (sm.prepare_file, sm.learn_profile, sm.write_report, sm.overlap_between_files, sm.folder_country_of)

        def fake_prepare(path, ctx, prof, cols, folder_country=None):
            self.calls.append(Path(path).name)
            h = sm.sha256_of(path)
            country = "CHAD" if Path(path).parent.name == "CHAD" else "ALGERIA"
            P = pd.DataFrame({"Country": [country, country], "District": ["d1", "d2"], "SIA_date": self.dates})
            ctx._file_records = getattr(ctx, "_file_records", {})
            ctx._file_records[h] = (Path(path).name, P.copy())
            s = {"name": Path(path).name, "size": 6, "hash": h, "layout": "template", "rows_read": 2, "rows_used": 2, "excluded": [], "new": self.new,
                 "existing_same": 2 - self.new, "existing_different": 0, "existing_units": 0, "qc_errors": 0, "qc_warnings": 0, "countries": country,
                 "status": "ready" if self.new else "nothing new", "why": "", "codes": [], "lookup_rounds": 0, "lookup_ok": 0}
            return s, P, {"hold": ["", ""], "held_other": pd.DataFrame(), "_builder": ctx.builder}
        sm.prepare_file = fake_prepare
        sm.learn_profile = lambda *a, **k: {}
        sm.write_report = lambda *a, **k: None
        sm.overlap_between_files = lambda *a, **k: pd.DataFrame()
        sm.folder_country_of = lambda rel, *a, **k: Path(rel).parts[0] if len(Path(rel).parts) > 1 else ""

    def tearDown(self):
        sm.prepare_file, sm.learn_profile, sm.write_report, sm.overlap_between_files, sm.folder_country_of = self.orig

    def run_it(self):
        self.calls.clear()
        sm.inspect_folder(self.ctx, self.folder, self.out, ["Country", "District"], log=lambda *a: None)
        return sorted(self.calls)

    def test_a_publish_for_another_country_changes_nothing_here(self):
        self.assertEqual(self.run_it(), ["a.xlsx", "b.xlsx", "c.xlsx"])
        live = self.live.copy()
        live.loc[3, "v"] = "2"                                              # a record of Chad changed
        self.ctx.live = live
        self.assertEqual(self.run_it(), ["c.xlsx"])                         # only the file of Chad is read again
        self.assertEqual(self.run_it(), [])

    def test_a_change_in_the_own_country_reads_the_file_again(self):
        self.run_it()
        live = self.live.copy()
        live.loc[0, "v"] = "2"
        self.ctx.live = live
        self.assertEqual(self.run_it(), ["a.xlsx", "b.xlsx"])               # both files of Algeria, not the one of Chad

    def test_added_records_do_not_matter_to_a_file_with_nothing_new(self):
        self.new = 0
        self.run_it()
        added = pd.concat([self.live, pd.DataFrame({"Country": ["ALGERIA", "CHAD"], "District": ["d5", "d6"], "v": ["1", "1"]})], ignore_index=True)
        self.ctx.live = added                                               # a publish only added records, after the last row
        self.assertEqual(self.run_it(), [])                                 # the records of these files are already in the live file: nothing to read again
        edited = added.copy()
        edited.loc[1, "v"] = "9"                                            # but a record the result knew changed
        self.ctx.live = edited
        self.assertEqual(self.run_it(), ["a.xlsx", "b.xlsx"])

    def test_added_records_make_a_file_with_new_records_read_again(self):
        self.run_it()                                                       # new = 2: the file waits for a decision
        added = pd.concat([self.live, pd.DataFrame({"Country": ["ALGERIA"], "District": ["d5"], "v": ["1"]})], ignore_index=True)
        self.ctx.live = added                                               # its new records may be the ones just added
        self.assertEqual(self.run_it(), ["a.xlsx", "b.xlsx"])

    def test_records_moved_in_the_live_file_are_read_again(self):
        self.new = 0
        self.run_it()
        self.ctx.live = self.live.iloc[::-1].reset_index(drop=True)         # same records, other places: the positions the results point to changed
        self.assertEqual(self.run_it(), ["a.xlsx", "b.xlsx", "c.xlsx"])

    def test_a_change_of_the_lookup_of_one_country(self):
        self.run_it()
        lk = self.lookup.copy()
        lk.loc[1, "r"] = "3"
        self.ctx.lookup = lk
        self.assertEqual(self.run_it(), ["c.xlsx"])

    def test_the_rules_changing_reads_everything_again(self):
        self.run_it()
        orig = sm.learn_profile
        sm.learn_profile = lambda *a, **k: {"values": {"Vaccine_type": {"nOPV2", "bOPV"}}}      # a new value in the live file
        try:
            self.assertEqual(self.run_it(), ["a.xlsx", "b.xlsx", "c.xlsx"])
        finally:
            sm.learn_profile = orig

    def test_today_matters_only_for_dates_ahead(self):
        dyn = sm.inspect_dynamic_context(self.ctx)
        past = {"live": {}, "lookup": {}, "day": "2026-12-01", "max_date": "2026-11-30", "appendable": False}
        ahead = dict(past, max_date="2026-12-20")
        nodate = dict(past, max_date=None)
        self.assertEqual(sm._deps_ok(past, dyn, "2026-12-02"), "same")      # another day, every date of the file already in the past: the same result
        self.assertEqual(sm._deps_ok(nodate, dyn, "2027-03-01"), "same")
        self.assertEqual(sm._deps_ok(ahead, dyn, "2026-12-02"), "")         # a date ahead of the day of the check: it may be flagged (or not) another day
        self.assertEqual(sm._deps_ok(ahead, dyn, "2026-12-01"), "same")     # the same day: nothing changed
        self.assertEqual(sm._deps_ok(None, dyn, "2026-12-01"), "")

    def test_signature_of_a_slice(self):
        a = sm._slice_prints(self.live, self.live["Country"].values)
        self.assertEqual(sm._sig(a["CHAD"])[0], 2)
        self.assertEqual(sm._sig(None), (0, -1, 0))
        same = sm._slice_prints(self.live.copy(), self.live["Country"].values)
        self.assertEqual(sm._sig(a["ALGERIA"]), sm._sig(same["ALGERIA"]))
        longer = sm._slice_prints(pd.concat([self.live, self.live.iloc[:1]], ignore_index=True), list(self.live["Country"]) + ["ALGERIA"])
        self.assertNotEqual(sm._sig(a["ALGERIA"]), sm._sig(longer["ALGERIA"]))
        self.assertEqual(sm._sig(longer["ALGERIA"], upto=sm._sig(a["ALGERIA"])[1]), sm._sig(a["ALGERIA"]))   # the first rows are the same


if __name__ == "__main__":
    unittest.main()
