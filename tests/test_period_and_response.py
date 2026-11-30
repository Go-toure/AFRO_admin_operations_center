"""A campaign written as a period is read by its start date, and a Response that is not a lookup name is corrected from the lookup
(author: Gorgui Ba Toure). Case: Madagascar Rnd2 sent 'MDG-2026-02_bOPV' with SIA_date '2026-10-05 to 2026-10-09'; the lookup has
MDG-2026-08-01_bOPV Rnd2 starting 2026-10-05."""
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "engine"))
import add_coadmin_columns as b          # noqa: E402


def lookup():
    L = pd.DataFrame({"OBR Name": ["MDG-2026-08-01_bOPV", "MDG-2026-08-01_bOPV", "MDG-2024-05-01_bOPV"],
                      "Round Number": ["Rnd1", "Rnd2", "Rnd2"], "Country": ["MADAGASCAR"] * 3,
                      "Round Start Date": ["2026-08-11", "2026-10-05", "2024-07-09"], "Vaccines": ["bOPV", "bOPV", "bOPV"]})
    L["_ck"] = L["Country"].map(b._lkc)
    L["_rk"] = L["OBR Name"].map(b._rk)
    L["_d"] = L["Round Start Date"]
    L["_rn"] = L["Round Number"].map(b._rnum)
    L["_vs"] = L["Vaccines"].map(b._vset)
    return L


class Period(unittest.TestCase):
    def test_start_of_a_period(self):
        for txt in ("2026-10-05 to 2026-10-09", "05/10/2026 - 09/10/2026", "5-9 Oct 2026", "from 5 to 9 October 2026",
                    "du 05 au 09 octobre 2026", "2026-10-05/2026-10-09", "5 Oct to 9 Nov 2026"):
            self.assertEqual(b.parse_sia_text(txt), pd.Timestamp("2026-10-05"), txt)

    def test_not_a_date_stays_empty(self):
        for txt in ("hello", "to", "12 - 15", "2026-10-05 - ", ""):
            self.assertTrue(pd.isna(b.parse_sia_text(txt)), txt)

    def test_single_dates_unchanged(self):
        self.assertEqual(b.parse_sia_text("18-sept-20"), pd.Timestamp("2020-09-18"))
        self.assertEqual(b.parse_sia_text("2026-10-05"), pd.Timestamp("2026-10-05"))


class ResponseName(unittest.TestCase):
    def frame(self, resp="MDG-2026-02_bOPV", vac="bOPV"):
        return pd.DataFrame({"Country": ["MADAGASCAR"] * 2, "Response": [resp] * 2, "SIA_date": [pd.Timestamp("2026-10-05")] * 2,
                             "Vaccine_type": [vac] * 2})

    def test_loose_corrects_the_code(self):
        out = b.align_response_names(self.frame(), lookup(), None, loose=True)
        self.assertEqual({v["set"]["Response"] for v in out.values()}, {"MDG-2026-08-01_bOPV"})
        self.assertEqual({v["confidence"] for v in out.values()}, {"medium"})

    def test_build_keeps_the_old_rule(self):
        self.assertEqual(b.align_response_names(self.frame(), lookup(), None), {})

    def test_other_country_code_is_not_renamed(self):
        self.assertEqual(b.align_response_names(self.frame("XXX-2026-02_bOPV"), lookup(), None, loose=True), {})

    def test_other_vaccine_is_not_renamed(self):
        self.assertEqual(b.align_response_names(self.frame(vac="nOPV2"), lookup(), None, loose=True), {})


if __name__ == "__main__":
    unittest.main()
