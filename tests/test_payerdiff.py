import json
import unittest
from unittest import mock

from payerdiff import query, update
from payerdiff.text import clean_title, compare, hide_codes, plain


def words(kind, parts):
    return [(sign, text.strip()) for sign, text in parts if sign != " "]


class Text(unittest.TestCase):
    def test_licensed_codes_go_and_public_ones_stay(self):
        self.assertEqual(hide_codes("CPT code 93000 and 0075T, HCPCS A9573"), "CPT code [code] and [code], HCPCS A9573")
        self.assertEqual(hide_codes("CPT® codes 81265-81268"), "CPT® codes [code]-[code]")
        for kept in ("NCA code CAG-00041", "codes: Baltimore, MD 21244-1850", "Transmittal 14086", "code pays $12,500", "ICD-10 code I42.01"):
            self.assertEqual(hide_codes(kept), kept)

    def test_licensed_descriptions_go(self):
        self.assertEqual(clean_title("Billing: CPT Code 87641 (Infectious agent (DNA or RNA), amplified)"), "Billing: CPT Code [code]")
        self.assertEqual(plain("<li>CPT code 93224, Heart rhythm recording</li>"), ["- CPT code [code]"])

    def test_double_escaped_markup_becomes_lines(self):
        markup = "&lt;p&gt;A.&amp;nbsp; General&lt;/p&gt;&lt;ol&gt;&lt;li&gt;One. Two;&lt;/li&gt;&lt;/ol&gt;"
        self.assertEqual(plain(markup), ["A. General", "- One.", "Two;"])
        self.assertEqual(plain(None), [])

    def test_only_the_changed_words_are_marked(self):
        (kind, parts), = compare(["Used to treat aortic stenosis."], ["Used to treat aortic valve diseases."])
        self.assertEqual((kind, words(kind, parts)), ("edit", [("-", "stenosis"), ("+", "valve diseases")]))

    def test_spacing_and_case_are_not_changes(self):
        self.assertEqual([kind for kind, _ in compare(["The  heart team; must"], ["the heart team must"])], ["same"])

    def test_added_and_removed_lines(self):
        result = compare(["Keep this line.", "Drop the registry rule."], ["Keep this line.", "Something else entirely now."])
        self.assertEqual(sorted(kind for kind, _ in result), ["cut", "new", "same"])


class Update(unittest.TestCase):
    def row(self, **changes):
        return {"document_display_id": "L1", "document_version": 2, "note": "", "title": "T", "updated_on": "12/18/2026",
                "contractor_name_type": "CGS Administrators, LLC\r\n(DME MAC)\r\n\r\nNoridian\r\n(DME MAC)",
                "effective_date": "N/A", "retirement_date": "N/A", "url": "u", **changes}

    def test_joint_contractors_and_split_states(self):
        rule = update.regional(self.row(), {"New York - Queens", "New York - Upstate", "Ohio"})
        self.assertEqual((rule["contractor"], rule["scope"]), ("CGS Administrators, LLC and Noridian", "DME"))
        self.assertEqual(rule["states"], ["New York", "Ohio"])
        self.assertIsNone(rule["effective"])

    def test_kinds(self):
        self.assertEqual(update.regional(self.row(note="Retired"), [])["kind"], "retired")
        proposed = update.regional(self.row(document_display_id="DL1", note="(Comments End 01/30/2027)"), [])
        self.assertEqual((proposed["kind"], proposed["comments_until"]), ("proposed", "2027-01-30"))

    def test_a_short_list_from_medicare_stops_the_run(self):
        with mock.patch.object(update.cms, "national_rules", return_value=[]), self.assertRaises(SystemExit):
            update.update_national({"national": {str(n): "" for n in range(10)}})


class Query(unittest.TestCase):
    def setUp(self):
        base = {"contractor": "", "title": "Wound care", "effective": None}
        files = {
            "changes.json": json.dumps([
                {**base, "id": "20.1", "kind": "national", "posted": "2999-01-02", "states": []},
                {**base, "id": "L1", "kind": "updated", "posted": "2999-01-01", "states": ["Texas"], "effective": "2999-02-01"},
                {**base, "id": "L2", "kind": "updated", "posted": "2000-01-01", "states": ["Ohio"]}]),
            "data/national/20.1.json": json.dumps([{"id": "20.1", "title": "T", "version": 1, "effective": None, "url": "u", "description": [], "coverage": ["Old."], "notes": []}]),
        }
        patch = mock.patch.object(query, "read", files.__getitem__)
        patch.start()
        self.addCleanup(patch.stop)

    def test_state_includes_national_and_drops_old(self):
        self.assertEqual([c["id"] for c in query.changes("tx")], ["20.1", "L1"])
        self.assertEqual([c["id"] for c in query.changes("Ohio")], ["20.1"])
        self.assertEqual([c["id"] for c in query.changes(upcoming=True)], ["L1"])

    def test_wrong_input_is_an_error_not_an_empty_answer(self):
        for call in (lambda: query.changes("Texass"), lambda: query.versions("L33912"), lambda: query.versions("../x"), lambda: query.diff("20.1")):
            self.assertRaises(query.NotFound, call)


if __name__ == "__main__":
    unittest.main()
