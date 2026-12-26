import json
import unittest
from unittest import mock

from payerdiff import query, regional, update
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
        self.assertEqual(plain("<p>CPT code 93312 (HCPCS code C8925 for surgery centers) should be billed once</p>", True),
                         ["CPT code [code] (HCPCS code C8925 for surgery centers) should be billed once"])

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


class Regional(unittest.TestCase):
    def test_strict_text_hides_every_licensed_code(self):
        for text, hidden in (("remove “81170” here", "remove “[code]” here"), ("(75790/75820)", "([2 codes])"),
                             ("added 0650U, 0651U, and 87494.", "added [3 codes]."), ("Codes 92973 (clot removal) apply", "Codes [code] apply"),
                             ("codes 64647,76942 and", "codes [2 codes] and"), ("with KX 97110", "with KX [code]")):
            self.assertEqual(hide_codes(text, strict=True), hidden)
        for kept in ("added J0897 and M79.12", "Transmittal 14086", "costs $12,500", "Baltimore, MD 21244-1850", "see A57114"):
            self.assertEqual(hide_codes(kept, strict=True), kept)

    def snapshot(self, **parts):
        return {"version": 1, "text": ["Same line."], "mentioned": set(), "billing": {}, "covered": {}, "denied": {}, **parts}

    def test_codes_that_came_and_went(self):
        old = self.snapshot(billing={"J0897": "Drug", "20552": "LICENSED"}, covered={(1, "I42.0", False): "Old", (1, "C61", False): "Stays"})
        new = self.snapshot(billing={"J0897": "Drug", "20553": "LICENSED", "Q5136": "Copy"}, covered={(1, "I42.00", False): "New", (2, "C61", False): "Stays"})
        result = regional.difference(old, new)
        self.assertEqual((result["covered_added"], result["covered_removed"], result["moved"]), ([["I42.00", "New"]], [["I42.0", "Old"]], 1))
        self.assertEqual((result["billing_added"], result["hidden_added"], result["hidden_removed"]), ([["Q5136", "Copy"]], 1, 1))
        self.assertNotIn("LICENSED", str(result))
        self.assertNotIn("2055", str(result))
        self.assertEqual(regional.summary({"kind": "updated", **result}),
                         "Adds 1 covered diagnosis and 2 billing codes, removes 1 covered diagnosis and 1 billing code, regroups 1 diagnosis")

    def test_changes_that_hiding_codes_would_mask(self):
        old = self.snapshot(mentioned={"64610"}, covered={(1, "C61", False): "x"})
        new = self.snapshot(mentioned={"64611"}, covered={(1, "C61", True): "x"})
        result = {"kind": "updated", **regional.difference(old, new)}
        self.assertEqual((result["moved"], result["starred"], result["swapped"]), (0, 1, 2))
        self.assertIs(regional.changed(result), True)

    def test_no_change_is_different_from_not_known(self):
        same = {"kind": "updated", **regional.difference(self.snapshot(), self.snapshot())}
        self.assertIs(regional.changed(same), False)
        self.assertIsNone(regional.changed({"kind": "updated"}))

    def test_the_newest_listed_version_wins(self):
        rows = [{"id": "A1", "version": "10"}, {"id": "A1", "version": "9"}, {"id": "A2", "version": "1"}]
        self.assertEqual({(row["id"], row["version"]) for row in regional.latest(rows)}, {("A1", "10"), ("A2", "1")})

    def test_earlier_version_skips_unpublished_numbers(self):
        with mock.patch.object(regional, "snapshot", lambda kind, number, version: {"version": version} if version in (2, 5) else None):
            self.assertEqual(regional.before("lcd", 1, 9, []), {"version": 5})
            self.assertIsNone(regional.before("lcd", 1, 2, []))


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
        base = {"contractor": "", "title": "Wound care", "effective": None, "coverage": True, "codes": []}
        files = {
            "changes.json": json.dumps([
                {**base, "id": "20.1", "kind": "national", "posted": "2999-01-02", "states": []},
                {**base, "id": "L1", "kind": "updated", "posted": "2999-01-01", "states": ["Texas"], "effective": "2999-02-01"},
                {**base, "id": "L3", "kind": "updated", "posted": "2998-01-01", "states": ["Texas"], "coverage": False},
                {**base, "id": "L2", "kind": "updated", "posted": "2000-01-01", "states": ["Ohio"]}]),
            "data/codes.json": json.dumps({"rules": {"L1": {"version": 1, "codes": ["J0897"]}}, "names": {}}),
            "data/national/20.1.json": json.dumps([{"id": "20.1", "title": "T", "version": 1, "effective": None, "url": "u", "description": [], "coverage": ["Old."], "notes": []}]),
        }
        patch = mock.patch.object(query, "read", files.__getitem__)
        patch.start()
        self.addCleanup(patch.stop)

    def test_state_includes_national_and_drops_old(self):
        self.assertEqual([c["id"] for c in query.changes("tx")], ["20.1", "L1"])
        self.assertEqual([c["id"] for c in query.changes("Ohio")], ["20.1"])
        self.assertEqual([c["id"] for c in query.changes(upcoming=True)], ["L1"])

    def test_updates_without_a_change_need_asking_for(self):
        self.assertEqual([c["id"] for c in query.changes("tx", everything=True)], ["20.1", "L1", "L3"])

    def test_billing_codes(self):
        self.assertEqual([c["id"] for c in query.changes(code="j0897")], ["L1"])
        with mock.patch.object(query, "LOCAL", query.Path("/nonexistent")):
            self.assertRaises(query.NotFound, query.changes, code="20552")
        self.assertRaises(query.NotFound, query.changes, code="banana")

    def test_wrong_input_is_an_error_not_an_empty_answer(self):
        for call in (lambda: query.changes("Texass"), lambda: query.versions("L33912"), lambda: query.versions("../x"), lambda: query.diff("20.1")):
            self.assertRaises(query.NotFound, call)


if __name__ == "__main__":
    unittest.main()
