"""Read the Medicare Coverage Database API."""
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

API = "https://api.coverage.cms.gov/v1/"
AGENT = "payerdiff (+https://github.com/RishiMaaran/payerdiff)"
REPORTS = {"final": "local-coverage-final-lcds", "article": "local-coverage-articles", "proposed": "local-coverage-proposed-lcds"}


_token, _lock = {"value": "", "until": 0}, threading.Lock()


def _bearer():
    """Taking a token means accepting CMS's licence for CPT, CDT and UB-04 codes. It lasts an hour."""
    with _lock:
        if time.time() > _token["until"]:
            _token.update(value=get("metadata/license-agreement")[0]["Token"], until=time.time() + 3000)
        return _token["value"]


def get(path, tries=4, licensed=False):
    headers = {"User-Agent": AGENT} | ({"Authorization": f"Bearer {_bearer()}"} if licensed else {})
    request = urllib.request.Request(API + path, headers=headers)
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(request, timeout=60) as reply:
                body = json.load(reply)
            more = body["meta"].get("next_token")
            if more and not licensed:
                raise RuntimeError(f"{path} has a second page, which this reader does not follow")
            data = body["data"] or []
            if more:
                data += get(re.sub(r"&next_token=.*", "", path) + f"&next_token={urllib.parse.quote(more)}", tries, licensed)
            return data
        except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError) as error:
            refused = isinstance(error, urllib.error.HTTPError) and error.code < 500 and error.code != 429
            if refused or attempt == tries - 1:
                raise
            time.sleep(5 * 2**attempt)


def get_all(paths):
    with ThreadPoolExecutor(4) as pool:
        return list(pool.map(get, paths))


def refreshed():
    """The day Medicare last published regional rules, as YYYYMMDD. It does so about once a week."""
    return get("metadata/local-data-schedule")[0]["refreshed_on_date"]


def regional_rules():
    """Every regional rule in force or proposed, each with the states it covers."""
    rows = {}
    for kind, report in REPORTS.items():
        for row in get(f"reports/{report}"):
            rows[row["document_display_id"], row["document_version"]] = {**row, "kind": kind, "states": set()}
    states = get("metadata/states")
    jobs = [(state["state_id"], report) for state in states for report in REPORTS.values()]
    replies = get_all([f"reports/{report}?state_id={state}" for state, report in jobs])
    names = {state["state_id"]: state["description"] for state in states}
    for (state, _), reply in zip(jobs, replies):
        for row in reply:
            key = row["document_display_id"], row["document_version"]
            if key in rows:
                rows[key]["states"].add(names[state])
    return list(rows.values())


def regional_updates(since):
    """Regional updates since a day. The API gives one week per call and goes back 51 weeks."""
    since = max(since, date.today() - timedelta(weeks=50))
    weeks = []
    while since <= date.today():
        weeks.append(f"reports/whats-new/local?start_date={since:%Y%m%d}&end_date={since + timedelta(7):%Y%m%d}")
        since += timedelta(7)
    return [row for week in get_all(weeks) for row in week]


def national_rules():
    return get("reports/national-coverage-ncd")


def national_postings():
    """When new national rule versions of the last 120 days went online, by (document id, version).
    The report also lists rules that were only re-saved, with a note such as "No policy changes"."""
    rows = get("reports/whats-new/national?document_type=NCD&timeframe=120")
    return {(int(row["document_id"]), int(row["document_version"])): day(row["last_updated"])
            for row in rows if row["whats_new_description"].lower().startswith("posted")}


def national_versions(document_id):
    versions = {int(row["document_version"]) for row in get(f"data/ncd/other-versions?ncdid={document_id}")}
    return [get(f"data/ncd?ncdid={document_id}&ncdver={version}")[0] for version in sorted(versions)]


def day(text):
    """CMS writes MM/DD/YYYY, or N/A."""
    try:
        return datetime.strptime(text.strip(), "%m/%d/%Y").date().isoformat()
    except (ValueError, AttributeError):
        return None
