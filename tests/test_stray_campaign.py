"""A campaign code that is not in the lookup, written for lines that repeat the districts of a lookup campaign of the same date, is moved to that
campaign and the exact copies are removed (author: Gorgui Ba Toure)."""
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "engine"))
import add_coadmin_columns as b          # noqa: E402

REAL, STRAY = "DRC-2026-09-sNID_nOPV_bOPV", "DRC-2026-sNIDs-04-nOPV"


def lookup():
    L = pd.DataFrame({"OBR Name": [REAL, "DRC-2026-03-NID_bOPV-nOPV"], "Round Number": ["Rnd1", "Rnd3"], "Country": ["DEMOCRATIC REPUBLIC OF THE CONGO"] * 2,
                      "Round Start Date": ["2026-09-03", "2026-08-11"], "Vaccines": ["nOPV2 & bOPV"] * 2})
    L["_ck"], L["_rk"] = L["Country"].map(b._lkc), L["OBR Name"].map(b._rk)
    L["_d"], L["_rn"], L["_vs"] = L["Round Start Date"], L["Round Number"].map(b._rnum), L["Vaccines"].map(b._vset)
    return L


def line(resp, rnd, prov, dist, pop, vacc, col="Total_Nbr_1dose_Plus_vaccPolio_0_59M", tot=None, date="2026-09-03"):
    r = {"Country": "DEMOCRATIC REPUBLIC OF THE CONGO", "Province": prov, "District": dist, "Admin_3": np.nan, "Response": resp, "Round_Add": rnd,
         "SIA_date": pd.Timestamp(date), "Vaccine_type": "nOPV2 & bOPV", "PopPolio": pop, "TotPop": tot, "TotalNbrVaccPolio": np.nan,
         "Total_Nbr_1dose_Plus_vaccPolio_0_59M": np.nan}
    r[col] = vacc
    return r


def frame():
    rows = [line(REAL, "Rnd1", "KINSHASA", "KALAMU I", 89038, 96619), line(REAL, "Rnd1", "KINSHASA", "KALAMU II", 75169, 79680),
            line(REAL, "Rnd1", "KASAI CENTRAL", "LUBONDAYI", 192, 39073, tot=960), line(REAL, "Rnd1", "KASAI CENTRAL", "BENA-TSHIADI", 31322, 31989),
            line(REAL, "Rnd1", "TSHOPO", "ISANGI", 50000, 52000),
            line(STRAY, "Rnd4", "KINSHASA", "KALAMU 1", 89038, 96619, col="TotalNbrVaccPolio"),
            line(STRAY, "Rnd4", "KINSHASA", "KALAMU 2", 75169, 79680, col="TotalNbrVaccPolio"),
            line(STRAY, "Rnd4", "KASAI CENTRAL", "LUBONDAIE", 39828, 39073, col="TotalNbrVaccPolio"),
            line(STRAY, "Rnd4", "KASAI CENTRAL", "BENA TSHADI", 31322, 31989, col="TotalNbrVaccPolio")]
    d = pd.DataFrame(rows).reset_index(drop=True)
    d["_row"] = d.index + 2
    return d


class Stray(unittest.TestCase):
    def test_roman_and_spelling(self):
        self.assertEqual(b._dn("Kalamu I"), b._dn("KALAMU 1"))
        self.assertEqual(b._dn("Bena-Tshiadi"), b._dn("BENA TSHIADI"))

    def test_copies_moved_and_removed(self):
        ren, drop, pop, log = b.find_stray_campaign_copies(frame(), lookup())
        self.assertEqual(sorted(ren), [5, 6, 7, 8])
        self.assertTrue(all(v == (REAL, "Rnd1") for v in ren.values()))
        self.assertEqual(list(drop[drop].index), [5, 6, 7, 8])
        self.assertEqual(len(log), 4)

    def test_population_that_cannot_be_right_is_corrected_from_the_copy(self):
        _, _, pop, _ = b.find_stray_campaign_copies(frame(), lookup())
        self.assertEqual([(i, c, n) for i, c, _, n, _ in pop], [(2, "PopPolio", 39828), (2, "TotPop", 199140)])

    def test_other_figures_are_kept_and_listed(self):
        d = frame()
        d.at[5, "TotalNbrVaccPolio"] = 40000
        ren, drop, _, log = b.find_stray_campaign_copies(d, lookup())
        self.assertFalse(drop[5])
        self.assertIn(5, ren)
        self.assertIn("kept", log[log["Original_row"] == 7]["Reason"].iloc[0])

    def test_campaign_of_the_lookup_is_left_alone(self):
        d = frame()
        d["Response"] = d["Response"].replace({STRAY: REAL})
        self.assertEqual(b.find_stray_campaign_copies(d, lookup())[0], {})

    def test_other_districts_are_not_taken(self):
        d = frame()
        d.loc[5:8, "District"] = ["NOWHERE A", "NOWHERE B", "NOWHERE C", "NOWHERE D"]
        self.assertEqual(b.find_stray_campaign_copies(d, lookup())[0], {})

    def test_no_campaign_of_the_lookup_that_day_is_not_guessed(self):
        d = frame()
        d.loc[5:8, "SIA_date"] = pd.Timestamp("2026-06-01")
        self.assertEqual(b.find_stray_campaign_copies(d, lookup())[0], {})

    def test_second_pass_has_nothing_to_do(self):
        d = frame()
        ren, drop, _, _ = b.find_stray_campaign_copies(d, lookup())
        d = d[~drop].copy()
        for i, (r_, n_) in ren.items():
            if i in d.index:
                d.at[i, "Response"], d.at[i, "Round_Add"] = r_, n_
        self.assertEqual(b.find_stray_campaign_copies(d, lookup())[0], {})


if __name__ == "__main__":
    unittest.main()
