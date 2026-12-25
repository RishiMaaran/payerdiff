"""Look things up in the published data. Used by the command line and the MCP server."""
import csv
import io
import json
import os
import re
import urllib.error
import urllib.request
from datetime import date, timedelta
from functools import cache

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


def changes(state="", days=30, kind="", search="", upcoming=False):
    """Newest first. National changes count for every state."""
    state = _state(state) if state else ""
    today = date.today()
    since, words = (today - timedelta(days)).isoformat(), search.lower().split()
    return [
        change for change in json.loads(read("changes.json"))
        if change["posted"] >= since
        and (not state or change["kind"] == "national" or state in change["states"])
        and (not kind or change["kind"] == kind)
        and (not upcoming or (change["effective"] or "") > today.isoformat() and change["kind"] not in ("retired", "proposed"))
        and _match(change, words)
    ]


def rules(search="", state=""):
    """Rules on Medicare's current lists, national ones first."""
    state = _state(state) if state else ""
    words = search.lower().split()
    return [
        row for row in csv.DictReader(io.StringIO(read("rules.csv")))
        if _match(row, words) and (not state or row["kind"] == "national" or state in row["states"].split("; "))
    ]


def versions(rule):
    if not NATIONAL_ID.fullmatch(rule):
        raise NotFound(f"{rule!r} is not a national rule number such as 20.32. Medicare does not allow the full text of regional rules (L and A numbers) to be shared here; open the rule's url instead.")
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


def diff(rule, old=0, new=0):
    """Changed lines only, as [-removed-] and {+added+}. The last two versions unless told otherwise."""
    known = {version["version"]: version for version in versions(rule)}
    new = new or max(known)
    old = old or max((version for version in known if version < new), default=0)
    if new not in known or old not in known:
        if len(known) == 1:
            raise NotFound(f"Rule {rule} has only one version on record, so there is nothing to compare.")
        raise NotFound(f"Rule {rule} has versions {', '.join(map(str, known))}.")
    before, after = known[old], known[new]
    lines = compare(before["description"] + before["coverage"], after["description"] + after["coverage"])
    marks = {" ": "{}", "-": "[-{}-]", "+": "{{+{}+}}"}
    changed = ["".join(marks[sign].format(piece) for sign, piece in parts) for kind, parts in lines if kind != "same"]
    note = next((line for line in after["notes"] if line not in before["notes"]), "")
    head = [f"{after['id']} {after['title']}", f"Version {old} to {new}, effective {after['effective'] or 'date not given'}", after["url"]]
    return "\n".join(head + ([f"Medicare's note: {note}"] if note else []) + [""] + (changed or ["The coverage text did not change."]))
