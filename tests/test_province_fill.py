"""An empty Province is filled from the district (geography reference built from the shapefile, then the live file); never guessed
(author: Gorgui Ba Toure)."""
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "engine"))
import add_coadmin_columns as b          # noqa: E402


def geo():
    g = pd.DataFrame({"country": ["MALAWI"] * 6, "province": ["NORTHERN", "NORTHERN", "CENTRAL", "SOUTHERN", "SOUTHERN", "CENTRAL"],
                      "district": ["MZIMBA", "KARONGA", "LILONGWE", "BLANTYRE", "ZOMBA", "KASUNGU"]})
    g["c_key"], g["p_key"], g["d_key"] = g.country.map(b._qcountry), g.province.map(b._qn), g.district.map(b._qn)
    return g


def frame(provs, dists, country="MALAWI"):
    return pd.DataFrame({"Country": [country] * len(dists), "Province": provs, "District": dists})


class ProvinceFill(unittest.TestCase):
    def test_exact_district(self):
        out = b.fill_missing_province(frame([None, np.nan, ""], ["Karonga", "LILONGWE", "zomba"]), geo())
        self.assertEqual([out[i][0] for i in (0, 1, 2)], ["NORTHERN", "CENTRAL", "SOUTHERN"])

    def test_qualifier_in_the_name(self):
        out = b.fill_missing_province(frame([None, None], ["Mzimba-North", "Mzimba-South"]), geo())
        self.assertEqual({v[0] for v in out.values()}, {"NORTHERN"})

    def test_close_spelling(self):
        self.assertEqual(b.fill_missing_province(frame([None], ["Blantyr"]), geo())[0][0], "SOUTHERN")

    def test_filled_province_is_kept(self):
        self.assertEqual(b.fill_missing_province(frame(["SOUTHERN"], ["Karonga"]), geo()), {})

    def test_unknown_district_is_not_guessed(self):
        self.assertEqual(b.fill_missing_province(frame([None], ["Nowhere"]), geo()), {})

    def test_district_in_two_provinces_is_not_guessed(self):
        g = pd.concat([geo(), pd.DataFrame({"country": ["MALAWI"], "province": ["SOUTHERN"], "district": ["KASUNGU"]}).assign(c_key="MALAWI", p_key="SOUTHERN", d_key="KASUNGU")], ignore_index=True)
        g["c_key"] = g.country.map(b._qcountry)
        self.assertEqual(b.fill_missing_province(frame([None], ["Kasungu"]), g), {})

    def test_live_file_when_the_reference_does_not_know_it(self):
        live = pd.DataFrame({"Country": ["MALAWI"], "Province": ["EASTERN"], "District": ["NEW DISTRICT"]})
        self.assertEqual(b.fill_missing_province(frame([None], ["New district"]), geo(), live)[0][0], "EASTERN")

    def test_na_is_a_placeholder_not_a_province(self):
        out = b.fill_missing_province(frame(["NA", "n/a", "-"], ["Karonga", "Zomba", "Lilongwe"]), geo())
        self.assertEqual([out[i][0] for i in (0, 1, 2)], ["NORTHERN", "SOUTHERN", "CENTRAL"])

    def test_na_in_the_live_file_is_never_the_answer(self):
        live = pd.DataFrame({"Country": ["MALAWI", "MALAWI"], "Province": ["NA", "NA"], "District": ["NEW DISTRICT", "NEW DISTRICT"]})
        self.assertEqual(b.fill_missing_province(frame([None], ["New district"]), geo(), live), {})

    def test_second_pass_has_nothing_to_do(self):
        d = frame(["NA", None], ["Karonga", "Zomba"])
        for i, (p_, _) in b.fill_missing_province(d, geo(), d).items():
            d.at[i, "Province"] = p_
        self.assertEqual(b.fill_missing_province(d, geo(), d), {})


if __name__ == "__main__":
    unittest.main()
