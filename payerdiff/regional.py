"""Say what an update to a regional rule changed, by comparing it with the version before it.

CMS serves this text behind a licence that covers CPT, CDT and UB-04 codes. Those codes are used here only to count
how many came and went. They are never saved. Diagnosis codes and HCPCS level II codes are public and are saved."""
import re

from . import cms
from .text import compare, plain

LCD_TEXT = ["indication", "diagnoses_support", "diagnoses_dont_support", "coding_guidelines", "doc_reqs", "util_guide", "associated_info"]
PUBLIC = re.compile(r"[A-CE-Z]\d{4}|[0-9A-HJ-NP-Z]{7}")  # HCPCS level II, and ICD-10-PCS for hospital procedures
LOOK_BACK = 15  # version numbers skip, because contractors save drafts that are never published


def address(change):
    """('lcd' or 'article', document number). A proposed rule has a number of its own, found only in its link."""
    number = re.search(r"(?:lcdid|articleid)=(\d+)", change["url"], re.I)
    return "article" if change["id"].startswith("A") else "lcd", int(number[1])


def rows(kind, part, number, version=0):
    path = f"data/{kind}{'/' + part if part else ''}?{kind}id={number}" + (f"&ver={version}" if version else "") + "&page_size=2000"
    return cms.get(path, licensed=True)


def latest(rules):
    """One row for each rule. Medicare lists a rule twice when its next version is already posted."""
    return list({row["id"]: row for row in sorted(rules, key=lambda row: int(row["version"]))}.values())


def billing(kind, number, version=0):
    """Billing codes in a rule, with their descriptions. CPT codes are in here too, so filter with PUBLIC before saving."""
    codes = {row["hcpc_code_id"]: row["long_description"] for row in rows(kind, "hcpc-code", number, version)}
    if kind == "article" and not codes:
        codes = {row["hcpc_code_id"]: row["long_description"] for row in rows(kind, "code-table", number, version)}
    return codes


def snapshot(kind, number, version=0):
    """The parts of one version that decide coverage, or None if CMS does not have it. 'mentioned' holds the CPT codes
    named in the text, so that swapping one for another still counts as a change."""
    found = rows(kind, "", number, version)
    if not found:
        return None
    main, mentioned = found[0], set()
    version = main[f"{kind}_version"]

    def lines(markup):
        return plain(markup, strict=True, seen=mentioned)

    def groups(part, field="paragraph"):
        return [line for group in rows(kind, part + "-group", number, version) for line in lines(group[field])]

    billing = {row["hcpc_code_id"]: row["long_description"] for row in rows(kind, "hcpc-code", number, version)}
    if kind == "lcd":
        text = [line for field in LCD_TEXT for line in lines(main[field])] + groups("hcpc-code")
        return {"version": version, "text": text, "mentioned": mentioned, "billing": billing, "covered": {}, "denied": {}}
    text = lines(main["description"]) + lines(main["other_comments"]) + groups("hcpc-code")
    for part, note in (("icd10-covered", "icd10_covered_ast"), ("icd10-noncovered", "icd10_noncovered_ast")):
        for group in rows(kind, part + "-group", number, version):
            text += lines(group["paragraph"]) + lines(group.get(note))
    billing |= {row["icd10_pcs_code_id"]: row["description"] for row in rows(kind, "icd10-pcs-code", number, version)}
    for row in rows(kind, "hcpc-modifier", number, version):
        modifier = row["hcpc_modifier_code_id"]
        if modifier.isdigit():  # part of CPT
            mentioned.add(f"modifier {modifier}")
        else:
            text.append(f"Modifier {modifier}")
    drugs = rows(kind, "code-table", number, version) if main["article_type"] == 3 else []
    for row in drugs:  # the lists of drugs that patients are expected to inject themselves
        billing.setdefault(row["hcpc_code_id"], row["long_description"])
        text += lines(", ".join(filter(None, [row["hcpc_code_id"], row["brand_name"], row["comments"],
                                              row["eff_date"] and f"from {row['eff_date']}", row["end_date"] and f"until {row['end_date']}"])))

    def diagnoses(part, group):
        return {(row[group], row["icd10_code_id"], row.get("asterisk") == "Y"): row["description"] for row in rows(kind, part, number, version)}

    return {"version": version, "text": text, "mentioned": mentioned, "billing": billing,
            "covered": diagnoses("icd10-covered", "icd10_covered_group"), "denied": diagnoses("icd10-noncovered", "icd10_noncovered_group")}


def before(kind, number, version, history):
    """The last version published before this one."""
    known = max((row[f"{kind}_version"] for row in history if row[f"{kind}_version"] < version), default=0)
    for older in range(version - 1, max(known - 1, version - LOOK_BACK, 0), -1):
        if found := snapshot(kind, number, older):
            return found
    return snapshot(kind, number, known) if 0 < known <= version - LOOK_BACK else None


def named(codes, wanted):
    """Sorted [code, description] pairs."""
    names = {code[1] if isinstance(code, tuple) else code: text for code, text in codes.items()}
    return [[code, " ".join(plain(names[code], strict=True))] for code in sorted(wanted)]


def difference(old, new):
    """What came and went between two snapshots. Text keeps one unchanged line on each side of a change."""
    result = {"previous": old["version"]}
    for name in ("covered", "denied"):
        a, b = {code for _, code, _ in old[name]}, {code for _, code, _ in new[name]}
        result[name + "_added"], result[name + "_removed"] = named(new[name], b - a), named(old[name], a - b)
    stay = {code for _, code, _ in old["covered"]} & {code for _, code, _ in new["covered"]}
    for name, place in (("moved", 0), ("starred", 2)):
        a, b = ({(key[1], key[place]) for key in side["covered"]} for side in (old, new))
        result[name] = len({code for code, _ in a ^ b if code in stay})
    a, b = set(old["billing"]), set(new["billing"])
    result["billing_added"] = named(new["billing"], filter(PUBLIC.fullmatch, b - a))
    result["billing_removed"] = named(old["billing"], filter(PUBLIC.fullmatch, a - b))
    result["swapped"] = len((old["mentioned"] ^ new["mentioned"]) - (a ^ b))
    result["hidden_added"] = len(b - a) - len(result["billing_added"])
    result["hidden_removed"] = len(a - b) - len(result["billing_removed"])

    lines = compare(old["text"], new["text"])
    near = {spot for n, (kind, _) in enumerate(lines) if kind != "same" for spot in (n - 1, n, n + 1)}
    shown, skipped = [], 0
    for n, (kind, parts) in enumerate(lines):
        if n not in near:
            skipped += 1
            continue
        if skipped:
            shown.append(["skip", skipped])
            skipped = 0
        shown.append([kind, parts])
    result["lines"] = shown + ([["skip", skipped]] if shown and skipped else [])
    result["lines_changed"] = sum(kind != "same" for kind, _ in lines)
    return result


def explain(change):
    """The contractor's own reason for the update and, when both versions exist, what is different."""
    kind, number = address(change)
    version = change["version"]
    history = rows(kind, "revision-history", number, version)
    note = [line for row in history if row[f"{kind}_version"] == version for line in plain(row["rev_hist_exp"], strict=True)]
    result = {"id": change["id"], "version": version, "kind": change["kind"], "note": note}
    if change["kind"] == "retired":
        return result
    new = snapshot(kind, number, version)
    if not new:
        return result
    if change["kind"] == "proposed":
        # A proposal is numbered after the rule it would replace: DL33822 proposes a new L33822.
        old = snapshot(kind, int(re.sub(r"\D", "", change["id"])))
        result["replaces"] = old is not None and int(re.sub(r"\D", "", change["id"])) != number
        old = old if result["replaces"] else None
    else:
        old = before(kind, number, version, history)
    if old:
        return result | difference(old, new)
    return result | {"first": version == 1 or not history}


def changed(detail):
    """True or False, or None when there was nothing to compare with."""
    if "previous" not in detail:
        return None
    return any(detail[key] for key in ("covered_added", "covered_removed", "denied_added", "denied_removed", "moved", "starred", "swapped",
                                       "billing_added", "billing_removed", "hidden_added", "hidden_removed", "lines_changed"))


def remarks(detail):
    """What the lists of codes and lines cannot show."""
    out = []
    if detail["moved"]:
        out.append(f"Covered diagnoses moved to another group: {detail['moved']}. A group decides which services a diagnosis goes with.")
    if detail["starred"]:
        out.append(f"Covered diagnoses that gained or lost a footnote mark: {detail['starred']}.")
    if detail["swapped"]:
        out.append(f"CPT codes or modifiers added to or taken out of the text: {detail['swapped']}. They show here as [code], so read the official page for them.")
    return out


def summary(detail):
    """One plain line, such as 'Adds 6 covered diagnoses, removes 1 billing code'."""
    def count(number, one, many=""):
        return f"{number:,} {one if number == 1 else many or one + 's'}"

    if "previous" not in detail:
        return {"retired": "Withdrawn", "proposed": "New rule proposed"}.get(detail["kind"]) or ("New rule" if detail.get("first") else "No earlier version to compare")
    parts = []
    for verb, key in (("adds", "_added"), ("removes", "_removed")):
        billing = len(detail["billing" + key]) + detail["hidden" + key]
        found = [count(len(detail["covered" + key]), "covered diagnosis", "covered diagnoses") if detail["covered" + key] else "",
                 count(len(detail["denied" + key]), "non-covered diagnosis", "non-covered diagnoses") if detail["denied" + key] else "",
                 count(billing, "billing code") if billing else ""]
        if any(found):
            parts.append(f"{verb} {' and '.join(filter(None, found))}")
    if detail["moved"]:
        parts.append(f"regroups {count(detail['moved'], 'diagnosis', 'diagnoses')}")
    if detail["starred"]:
        parts.append(f"changes the footnote on {count(detail['starred'], 'diagnosis', 'diagnoses')}")
    if detail["swapped"]:
        parts.append(f"changes {count(detail['swapped'], 'CPT code')} named in the text")
    if detail["lines_changed"]:
        parts.append(f"changes {count(detail['lines_changed'], 'line')} of text")
    text = ", ".join(parts) or "no change to coverage text or codes"
    return text[0].upper() + text[1:]
