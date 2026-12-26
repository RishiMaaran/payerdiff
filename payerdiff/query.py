"""Look things up in the published data. Used by the command line and the MCP server."""
import csv
import io
import json
import os
import re
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from functools import cache
from pathlib import Path

from . import regional
from .text import compare

SOURCE = os.environ.get("PAYERDIFF_SOURCE", "https://rishimaaran.github.io/payerdiff/").rstrip("/") + "/"
POSTAL = dict(pair.strip().split(" ", 1) for pair in (
    "AL Alabama,AK Alaska,AZ Arizona,AR Arkansas,CA California,CO Colorado,CT Connecticut,DE Delaware,DC District of "
    "Columbia,FL Florida,GA Georgia,HI Hawaii,ID Idaho,IL Illinois,IN Indiana,IA Iowa,KS Kansas,KY Kentucky,LA Louisiana,ME "
    "Maine,MD Maryland,MA Massachusetts,MI Michigan,MN Minnesota,MS Mississippi,MO Missouri,MT Montana,NE Nebraska,NV "
    "Nevada,NH New Hampshire,NJ New Jersey,NM New Mexico,NY New York,NC North Carolina,ND North Dakota,OH Ohio,OK "
    "Oklahoma,OR Oregon,PA Pennsylvania,PR Puerto Rico,RI Rhode Island,SC South Carolina,SD South Dakota,TN Tennessee,TX "
    "Texas,UT Utah,VT Vermont,VA Virginia,WA Washington,WV West Virginia,WI Wisconsin,WY Wyoming "
).split(","))
NATIONAL_ID = re.compile(r"\d+(\.\d+)+")
STATE_ID = re.compile(r"(?:L|A|DL|DA)\d+")
CPT = re.compile(r"\d{4}[0-9TUFM]")
LOCAL = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "payerdiff/licensed-codes.json"
MARKS = {" ": "{}", "-": "[-{}-]", "+": "{{+{}+}}"}


class NotFound(Exception):
    pass


@cache
def read(path):
    request = urllib.request.Request(SOURCE + path, headers={"User-Agent": "payerdiff"})
    with urllib.request.urlopen(request, timeout=30) as reply:
        return reply.read().decode()


def _match(row, words):
    text = f"{row['title']} {row['contractor']} {row['id']}".lower()
    return all(word in text for word in words)


def _state(name):
    """Accept any casing and postal codes. Reject unknown names, because an empty answer would read as 'nothing changed'."""
    name = POSTAL.get(name.strip().upper(), name.strip())
    known = {state for change in json.loads(read("changes.json")) for state in change["states"]}
    for state in known:
        if state.lower() == name.lower():
            return state
    raise NotFound(f"No state called {name!r}. Known names: {', '.join(sorted(known))}")


def build_index():
    """Read which rules hold which CPT codes from CMS and keep it on this computer. Only new versions are read again."""
    old = json.loads(LOCAL.read_text()) if LOCAL.exists() else {}
    listed = regional.latest(row for row in rules() if row["kind"] == "updated")
    new = [row for row in listed if old.get(row["id"], {}).get("version") != row["version"]]
    with ThreadPoolExecutor(8) as pool:
        found = list(pool.map(lambda row: sorted(regional.billing(*regional.address(row), int(row["version"]))), new))
    index = {row["id"]: old.get(row["id"]) for row in listed}
    index |= {row["id"]: {"version": row["version"], "codes": codes} for row, codes in zip(new, found)}
    LOCAL.parent.mkdir(parents=True, exist_ok=True)
    LOCAL.write_text(json.dumps(index))
    return len(index), len(new)


def holding(code):
    """Rules in force that hold a billing code. National rules do not list codes, so they are never in here."""
    code = code.strip().upper()
    if regional.PUBLIC.fullmatch(code):
        entries = json.loads(read("data/codes.json"))["rules"]
    elif CPT.fullmatch(code):
        if not LOCAL.exists():
            raise NotFound(f"{code} is a CPT code, which may not be published. Run 'payerdiff index --accept-licence' once to look up CPT codes on this computer.")
        entries = json.loads(LOCAL.read_text())
    else:
        raise NotFound(f"{code!r} is not a billing code such as J0897 or 20552.")
    return {rule for rule, entry in entries.items() if code in entry["codes"]}


def changes(state="", days=30, kind="", search="", upcoming=False, code="", everything=False):
    """Newest first. National changes count for every state. Updates that changed no coverage text or codes are left out
    unless 'everything' is set. 'code' takes one or more billing codes, separated by commas."""
    codes = [part.strip().upper() for part in code.split(",") if part.strip()]
    held = {rule for part in codes for rule in holding(part)}
    state = _state(state) if state else ""
    today = date.today()
    since, words = (today - timedelta(days)).isoformat(), search.lower().split()
    return [
        change for change in json.loads(read("changes.json"))
        if change["posted"] >= since
        and (not state or change["kind"] == "national" or state in change["states"])
        and (not kind or change["kind"] == kind)
        and (not upcoming or (change["effective"] or "") > today.isoformat() and change["kind"] not in ("retired", "proposed"))
        and (everything or kind == "retired" or change["coverage"] is not False)
        and (not codes or change["id"] in held or any(part in change["codes"] for part in codes))
        and _match(change, words)
    ]


def rules(search="", state="", code=""):
    """Rules on Medicare's current lists, national ones first."""
    state = _state(state) if state else ""
    held = holding(code) if code else None
    words = search.lower().split()
    return [
        row for row in csv.DictReader(io.StringIO(read("rules.csv")))
        if _match(row, words) and (held is None or row["id"] in held) and (not state or row["kind"] == "national" or state in row["states"].split("; "))
    ]


def versions(rule):
    if not NATIONAL_ID.fullmatch(rule):
        raise NotFound(f"{rule!r} is not a national rule number such as 20.32. The full text of state rules (L and A numbers) is on the official page only; use diff to see what changed in one.")
    try:
        return json.loads(read(f"data/national/{rule}.json"))
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise NotFound(f"There is no national rule {rule}.") from None
        raise


def text(rule):
    current = versions(rule)[-1]
    return "\n".join([f"{current['id']} {current['title']}", f"Version {current['version']}, effective {current['effective'] or 'date not given'}",
                      current["url"], "", *current["description"], *current["coverage"]])


def _state_diff(rule, version):
    """The latest update that changed coverage, or the one asked for."""
    try:
        details = json.loads(read(f"data/regional/{rule}.json"))
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise NotFound(f"No update to {rule} is on record. Records start in January 2026.") from None
        raise
    known = [detail for detail in details if not version or detail["version"] == version]
    if not known:
        raise NotFound(f"{rule} has updates {', '.join(str(detail['version']) for detail in details)} on record.")
    detail = next((detail for detail in known if regional.changed(detail)), known[0])
    change = next(c for c in json.loads(read("changes.json")) if (c["id"], c["version"], c["kind"]) == (rule, detail["version"], detail["kind"]))
    against = f", compared with version {detail['previous']}" if "previous" in detail else ""
    out = [f"{rule} {change['title']}", f"Version {detail['version']}{against}, posted {change['posted']}, effective {change['effective'] or 'date not given'}",
           change["official"], "", change["what"]]
    if detail["note"]:
        out += ["", "Reason given by the contractor:", *detail["note"]]
    if "previous" not in detail:
        return "\n".join(out)
    for title, key in (("Diagnoses now covered", "covered_added"), ("Diagnoses no longer covered", "covered_removed"),
                       ("Diagnoses now listed as not covered", "denied_added"), ("Diagnoses no longer listed as not covered", "denied_removed"),
                       ("Billing codes added", "billing_added"), ("Billing codes removed", "billing_removed")):
        if detail[key]:
            out += ["", title + ":", *(f"{code} {name}" for code, name in detail[key])]
    for verb, key in (("added", "hidden_added"), ("removed", "hidden_removed")):
        if detail[key]:
            out += ["", f"CPT codes {verb}: {detail[key]}. They are listed on the official page."]
    out += ["", *regional.remarks(detail)] if regional.remarks(detail) else []
    text = ["".join(MARKS[sign].format(piece) for sign, piece in parts) for kind, parts in detail["lines"] if kind not in ("same", "skip")]
    return "\n".join(out + (["", "Text:", *text] if text else []))


def diff(rule, old=0, new=0):
    """Changed lines only, as [-removed-] and {+added+}. The last two versions unless told otherwise.
    For a state rule, give at most one version: the update to look at."""
    if STATE_ID.fullmatch(rule.upper()):
        return _state_diff(rule.upper(), new or old)
    known = {version["version"]: version for version in versions(rule)}
    new = new or max(known)
    old = old or max((version for version in known if version < new), default=0)
    if new not in known or old not in known:
        if len(known) == 1:
            raise NotFound(f"Rule {rule} has only one version on record, so there is nothing to compare.")
        raise NotFound(f"Rule {rule} has versions {', '.join(map(str, known))}.")
    before, after = known[old], known[new]
    lines = compare(before["description"] + before["coverage"], after["description"] + after["coverage"])
    changed = ["".join(MARKS[sign].format(piece) for sign, piece in parts) for kind, parts in lines if kind != "same"]
    note = next((line for line in after["notes"] if line not in before["notes"]), "")
    head = [f"{after['id']} {after['title']}", f"Version {old} to {new}, effective {after['effective'] or 'date not given'}", after["url"]]
    return "\n".join(head + ([f"Medicare's note: {note}"] if note else []) + [""] + (changed or ["The coverage text did not change."]))
