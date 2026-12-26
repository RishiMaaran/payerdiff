"""Fetch the rules and write docs/data/ and rules/. Run by the daily job: python -m payerdiff.update"""
import csv
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from pathlib import Path

from . import cms, regional as state_rules
from .text import clean_title, plain

ROOT = Path(__file__).resolve().parent.parent
DATA, NATIONAL, RULES = ROOT / "docs/data", ROOT / "docs/data/national", ROOT / "rules/national"
REGIONAL = DATA / "regional"
COLUMNS = ["id", "version", "kind", "title", "contractor", "scope", "states", "posted", "effective", "retired", "url"]
PAGE = "https://www.cms.gov/medicare-coverage-database/view/ncd.aspx?ncdid={}&ncdver={}"


def contractor(text):
    """'Palmetto GBA\\r\\n(HHH MAC)' becomes ('Palmetto GBA', 'HHH'). Joint rules list several companies."""
    names, scopes = [], []
    for part in re.split(r"\r?\n\s*\r?\n", text.strip()):
        name, _, scope = part.partition("\n")
        names.append(name.strip())
        scopes += [re.sub(r"^MAC - |\s*MAC$", "", bit.strip()) for bit in scope.strip().strip("()").split(",")]
    return " and ".join(dict.fromkeys(names)), ", ".join(dict.fromkeys(filter(None, scopes)))


def regional(row, states):
    name, scope = contractor(row["contractor_name_type"])
    note = row["note"] or ""
    proposed = row["document_display_id"].startswith("D")
    kind = "retired" if "Retired" in note else "proposed" if proposed else "updated"
    comments = re.search(r"Comments End (\d\d/\d\d/\d{4})", note)
    return {
        "id": row["document_display_id"],
        "version": row["document_version"],
        "kind": kind,
        "title": clean_title(row["title"]),
        "contractor": name,
        "scope": scope,
        "states": sorted({state.split(" - ")[0] for state in states}),
        "posted": cms.day(row["updated_on"]),
        "effective": cms.day(row["effective_date"]),
        "retired": cms.day(row["retirement_date"]),
        "comments_until": cms.day(comments[1]) if comments else None,
        "url": row["url"],
    }


def national(row):
    return {
        "id": row["document_display_id"],
        "version": int(row["document_version"]),
        "title": clean_title(row["title"]),
        "effective": cms.day(row["effective_date"]),
        "implementation": cms.day(row["implementation_date"]),
        "benefit": " ".join((row["benefit_category"] or "").split()),
        "description": plain(row["item_service_description"]),
        "coverage": plain(row["indications_limitations"]) + plain(row["other_text"]),
        "notes": plain(row["revision_history"]),
        "url": PAGE.format(row["document_id"], row["document_version"]),
    }


def markdown(rule):
    facts = [("Version", rule["version"]), ("Effective", rule["effective"] or "long-standing, no date given"),
             ("Implementation", rule["implementation"]), ("Benefit", rule["benefit"]), ("Source", rule["url"])]
    out = [f"# {rule['id']} {rule['title']}", ""] + [f"- {name}: {value}" for name, value in facts if value]
    for heading, part in (("Description", "description"), ("Coverage", "coverage"), ("Revision notes", "notes")):
        if rule[part]:
            out += ["", f"## {heading}", ""] + rule[part]
    return "\n".join(out) + "\n"


def load(path, default):
    return json.loads(path.read_text()) if path.exists() else default


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=1) + "\n")


def update_national(state):
    """Read the full text again only for rules that Medicare touched since the last run."""
    listed = cms.national_rules()
    if len(listed) < 0.9 * len(state["national"]):
        sys.exit(f"Medicare listed {len(listed)} national rules, down from {len(state['national'])}. Nothing was changed.")
    seen, postings = {}, cms.national_postings()
    for row in listed:
        rule, stamp = row["document_display_id"], f"{row['document_version']}@{row['last_updated_sort']}"
        seen[rule] = stamp
        if state["national"].get(rule) == stamp:
            continue
        path = NATIONAL / f"{rule}.json"
        posted = {old["version"]: old.get("posted") for old in load(path, [])}
        versions = [national(version) for version in cms.national_versions(row["document_id"])]
        for version in versions:
            number = version["version"]
            version["id"] = rule  # early versions carry a number from an older scheme, such as 35-10
            version["posted"] = posted.get(number) or postings.get((int(row["document_id"]), number))
            if posted and number not in posted:
                version["posted"] = cms.day(row["last_updated"])
        save(path, versions)
        RULES.mkdir(parents=True, exist_ok=True)
        (RULES / f"{rule}.md").write_text(markdown(versions[-1]))
        print("national", rule, versions[-1]["title"])
    state["national"] = seen


def update_regional(state):
    day = cms.refreshed()
    if state["regional"] == day:
        return
    rules = [regional(row, row["states"]) for row in cms.regional_rules()]
    with_old = DATA / "rules.csv"
    before = sum(1 for _ in with_old.open()) - 1 if with_old.exists() else 0
    if len(rules) < 0.9 * before:
        sys.exit(f"Medicare listed {len(rules)} regional rules, down from {before}. Nothing was changed.")
    where = {(rule["id"], rule["version"]): rule["states"] for rule in rules}
    by_id = {rule["id"]: rule["states"] for rule in rules}
    by_company = {}
    for rule in rules:
        by_company.setdefault((rule["contractor"], rule["scope"]), set()).update(rule["states"])

    changes = {(c["id"], c["version"], c["kind"]): c for c in load(DATA / "changes.json", [])}
    # Three weeks of overlap, because Medicare sometimes adds an update late.
    since = date.fromisoformat(max((c["posted"] for c in changes.values()), default="2000-01-01")) - timedelta(21)
    for row in cms.regional_updates(since):
        change = regional(row, [])
        # Rules that are gone from the list no longer say where they applied, so use the company's area.
        area = where.get((change["id"], change["version"])) or by_id.get(change["id"])
        change["states"] = sorted(area or by_company.get((change["contractor"], change["scope"]), []))
        changes[change["id"], change["version"], change["kind"]] = change
    save(DATA / "changes.json", sorted(changes.values(), key=lambda c: (c["posted"], c["id"], c["version"]), reverse=True))

    with with_old.open("w", newline="") as file:
        table = csv.DictWriter(file, COLUMNS, extrasaction="ignore", lineterminator="\n")
        table.writeheader()
        for rule in sorted(rules, key=lambda r: (r["id"], r["version"])):
            table.writerow({**rule, "states": "; ".join(rule["states"])})
    state["regional"] = day
    print("regional", len(rules), "rules,", len(changes), "changes")


def update_details():
    """Compare each regional update with the version before it. Saved rule by rule, so a broken run picks up where it stopped."""
    waiting = {}
    for change in load(DATA / "changes.json", []):
        waiting.setdefault(change["id"], []).append(change)
    known = {rule: load(REGIONAL / f"{rule}.json", []) for rule in waiting}
    for rule, details in known.items():
        done = {(detail["version"], detail["kind"]) for detail in details}
        waiting[rule] = [change for change in waiting[rule] if (change["version"], change["kind"]) not in done]
    with ThreadPoolExecutor(12) as pool:
        jobs = {pool.submit(lambda changes: [state_rules.explain(change) for change in changes], changes): rule for rule, changes in waiting.items() if changes}
        for job in as_completed(jobs):
            rule = jobs[job]
            save(REGIONAL / f"{rule}.json", sorted(known[rule] + job.result(), key=lambda detail: detail["version"], reverse=True))
    print("details for", len(jobs), "rules")


def update_codes():
    """Which public billing codes each regional rule in force covers. Read again only for new versions."""
    path = DATA / "codes.json"
    old = load(path, {"rules": {}, "names": {}})
    with (DATA / "rules.csv").open() as file:
        listed = state_rules.latest(row for row in csv.DictReader(file) if row["kind"] != "proposed")
    new = [row for row in listed if old["rules"].get(row["id"], {}).get("version") != int(row["version"])]
    with ThreadPoolExecutor(12) as pool:
        found = list(pool.map(lambda row: state_rules.billing(*state_rules.address(row), int(row["version"])), new))
    names = old["names"]
    for row, codes in zip(new, found):
        public = {code: name for code, name in codes.items() if state_rules.PUBLIC.fullmatch(code)}
        old["rules"][row["id"]] = {"version": int(row["version"]), "codes": sorted(public)}
        names |= {code: name for code, name in state_rules.named(public, public)}
    current = {row["id"] for row in listed}
    rules = {rule: entry for rule, entry in sorted(old["rules"].items()) if rule in current}
    used = {code for entry in rules.values() for code in entry["codes"]}
    save(path, {"rules": rules, "names": {code: names[code] for code in sorted(used)}})
    print("codes for", len(new), "rules")


def main():
    state = load(DATA / "state.json", {"national": {}, "regional": ""})
    update_national(state)
    update_regional(state)
    save(DATA / "state.json", state)
    update_details()
    update_codes()


if __name__ == "__main__":
    main()
