"""Build docs/ from docs/data. Run by the daily job: python -m payerdiff.site"""
import csv
import json
from datetime import date, datetime, timedelta, timezone
from email.utils import format_datetime
from html import escape
from pathlib import Path

from .regional import changed, remarks, summary
from .text import compare
from .update import COLUMNS, DATA, NATIONAL, REGIONAL, ROOT

DOCS = ROOT / "docs"
SITE = "https://rishimaaran.github.io/payerdiff/"
REPO = "https://github.com/RishiMaaran/payerdiff"
ROWS = 40  # rows in the page itself; app.js loads the rest


def nice(day, year=True):
    if not day:
        return ""
    when = date.fromisoformat(day)
    return f"{when:%b} {when.day}" + (f", {when.year}" if year else "")


def redline(old, new):
    return compare(old["description"] + old["coverage"], new["description"] + new["coverage"])


def national_changes(rules):
    """One entry for each new version of a national rule."""
    changes = []
    for versions in rules.values():
        for old, new in zip(versions, versions[1:]):
            lines = redline(old, new)
            count = sum(kind != "same" for kind, _ in lines)
            changes.append({
                "id": new["id"], "version": new["version"], "kind": "national", "title": new["title"],
                "contractor": "Medicare", "scope": "", "states": [],
                "posted": new["posted"] or new["effective"], "effective": new["effective"], "retired": None,
                "comments_until": None, "url": f"{SITE}ncd/{new['id']}.html",
                "what": f"Changes {count:,} {'line' if count == 1 else 'lines'} of text" if count else "No change to coverage text or codes",
                "coverage": count > 0, "codes": [],
            })
    return [change for change in changes if change["posted"]]


def regional_changes(changes, details):
    """Add what each update did. 'coverage' is false when the text and codes stayed the same, null when that is unknown."""
    found = {(rule, detail["version"], detail["kind"]): detail for rule, entries in details.items() for detail in entries}
    result = []
    for change in changes:
        detail = found[change["id"], change["version"], change["kind"]]
        codes = {code for key in detail if key.endswith(("_added", "_removed")) and not key.startswith("hidden") for code, _ in detail[key]}
        result.append({**change, "url": f"{SITE}rule/{change['id']}.html", "official": change["url"],
                       "what": summary(detail), "coverage": changed(detail), "codes": sorted(codes)})
    return result


def status(change, today):
    if change["kind"] == "retired":
        return "Retired " + nice(change["retired"]) if change["retired"] else "Retired"
    if change["kind"] == "proposed":
        until = change["comments_until"]
        return f"Comments open until {nice(until)}" if until and until >= today else "Proposed"
    if not change["effective"]:
        return ""
    return ("Starts " if change["effective"] > today else "In effect since ") + nice(change["effective"])


def place(change):
    states = change["states"]
    if change["kind"] == "national":
        return "Nationwide"
    return ", ".join(states) if len(states) <= 3 else f"{len(states)} states and territories"


def row(change, today):
    link = change["url"].removeprefix(SITE)
    return (
        f'<li><time datetime="{change["posted"]}">{nice(change["posted"], False)}</time>'
        f'<div><a href="{escape(link)}">{escape(change["title"])}</a><p class="what">{escape(change["what"])}</p>'
        f'<p>{escape(place(change))}<span>{escape(change["id"])}</span></p></div>'
        f'<p class="when">{escape(status(change, today))}</p></li>'
    )


def pieces(parts):
    tag = {"-": "<del>{}</del>", "+": "<ins>{}</ins>", " ": "{}"}
    return "".join(tag[sign].format(escape(text)) for sign, text in parts)


def line(kind, parts):
    text = pieces(parts)
    item = parts[0][1].startswith("- ")
    return f'<p class="{kind}{" item" if item else ""}">{text.replace("- ", "", 1) if item else text}</p>'


def lines_html(lines, around=1):
    """Changed lines with a little of the text around them. Longer unchanged runs fold away."""
    out, run = [], []

    def flush(last=False):
        first = not out
        head = [] if first else run[:around]
        tail = [] if last else run[len(head):][-around:]
        middle = run[len(head) : len(run) - len(tail)]
        out.extend(line("same", parts) for parts in head)
        if len(middle) > 2:
            body = "".join(line("same", parts) for parts in middle)
            out.append(f"<details><summary>{len(middle)} unchanged lines</summary>{body}</details>")
        else:
            out.extend(line("same", parts) for parts in middle)
        out.extend(line("same", parts) for parts in tail)
        run.clear()

    for kind, parts in lines:
        if kind == "same":
            run.append(parts)
        else:
            flush()
            out.append(line(kind, parts))
    flush(last=True)
    return "\n".join(out)


def page(path, title, description, body, script=False):
    up = "../" * path.count("/")
    (DOCS / path).parent.mkdir(parents=True, exist_ok=True)
    (DOCS / path).write_text(f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<meta name="description" content="{escape(description)}">
<meta property="og:title" content="{escape(title)}">
<meta property="og:description" content="{escape(description)}">
<meta property="og:image" content="{SITE}social.png">
<meta name="twitter:card" content="summary_large_image">
<link rel="canonical" href="{SITE}{"" if path == "index.html" else path}">
<link rel="icon" href="{up}icon.svg">
<link rel="preload" href="{up}fonts/source-serif.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="{up}style.css">
<link rel="alternate" type="application/rss+xml" title="All changes" href="{SITE}feeds/all.xml">
</head>
<body>
<header class="top"><a class="name" href="{up or "./"}">payer<ins>diff</ins></a>
<nav><a href="{up}national.html">National rules</a><a href="{up}feeds.html">Feeds</a><a href="{REPO}">GitHub</a></nav></header>
{body}
<footer><p>Built from the public Medicare Coverage Database. Not run or endorsed by CMS. Check the official page before you bill or appeal.</p></footer>
{f'<script src="{up}app.js" defer></script>' if script else ""}
</body>
</html>
""")


def index(changes, rules, total, states, today):
    latest = next(c for c in changes if c["kind"] == "national" and c["coverage"])
    versions = rules[latest["id"]]
    new = next(v for v in versions if v["version"] == latest["version"])
    old = versions[versions.index(new) - 1]
    changed = [line for line in redline(old, new) if line[0] != "same"]
    # The most telling lines are the ones where words were swapped, so they come first.
    shown = sorted(changed, key=lambda line: line[0] != "edit")[:3]
    shown = [line for line in changed if line in shown]
    options = "".join(f"<option>{escape(state)}</option>" for state in states)
    soon = sum(bool(c["effective"] and c["effective"] > today and c["kind"] not in ("retired", "proposed")) for c in changes)
    year = (date.fromisoformat(today) - timedelta(365)).isoformat()
    updates = [c for c in changes if c["kind"] == "updated" and c["posted"] >= year]
    same = sum(c["coverage"] is False for c in updates)
    real = [c for c in changes if c["coverage"] is not False]
    page("index.html", "payerdiff: what changed in Medicare's coverage rules",
         "Every update to Medicare's coverage rules, compared with the version before: which diagnoses and billing codes were added or removed, and which words changed.",
         f"""<main>
<section class="hero">
<div><h1>See which Medicare updates change what is covered</h1>
<p>Medicare posted {len(updates):,} state rule updates in the last year. {same:,} of them changed no coverage text or codes. Each one is compared here with the version before it.</p>
<div class="actions"><a class="button" href="#changes">Find your state</a><a href="{REPO}#use-it-from-code">Use the data</a></div></div>
<article class="sheet"><h2><a href="ncd/{latest["id"]}.html">{escape(new["title"])}</a></h2>
<p class="meta">Rule {latest["id"]}, version {old["version"]} to {new["version"]}, posted {nice(latest["posted"])}</p>
{"".join(f'<p class="{kind}">{pieces([(sign, text.removeprefix("- ") if n == 0 else text) for n, (sign, text) in enumerate(parts)])}</p>' for kind, parts in shown)}
<p class="more"><a href="ncd/{latest["id"]}.html">Read all {len(changed)} changed lines</a></p></article>
</section>
<section id="changes"><h2>Changes</h2>
<form role="search"><label>State<select name="state"><option value="">All states</option>{options}</select></label>
<label>Show<select name="show"><option value="">Changes to coverage</option><option value="all">Every update</option><option value="soon">Not started yet ({soon})</option><option value="national">National</option><option value="updated">State</option><option value="proposed">Proposed</option><option value="retired">Withdrawn</option></select></label>
<label class="wide">Search<input name="q" type="search" placeholder="Drug, test, rule number or billing code"></label></form>
<p id="count" role="status">The {ROWS} latest changes to coverage</p>
<div id="codes"></div>
<ol class="log" id="log">{"".join(row(c, today) for c in real[:ROWS])}</ol>
<button id="more" class="button" hidden>Show more</button></section>
</main>""", script=True)


def rule_page(versions, today):
    new = versions[-1]
    parts = []
    for old, version in reversed(list(zip(versions, versions[1:]))):
        lines = redline(old, version)
        changed = sum(kind != "same" for kind, _ in lines)
        note = version["notes"][0] if version["notes"] and version["notes"][0] not in old["notes"] else ""
        parts.append(f"""<article class="sheet" id="v{version["version"]}"><h2>Version {old["version"]} to {version["version"]}</h2>
<p class="meta">{escape(status({**version, "kind": "national"}, today)) or "No start date given"}{f", {changed} lines changed" if changed else ""}</p>
{f'<p class="note">{escape(note)}</p>' if note else ""}
{lines_html(lines) if changed else "<p>The coverage text did not change.</p>"}</article>""")
    text = lines_html([("same", [(" ", line)]) for line in new["description"] + new["coverage"]]) if len(versions) == 1 else ""
    if text:
        text = "".join(f"<p>{escape(line)}</p>" for line in new["description"] + new["coverage"])
        parts.append(f'<article class="sheet"><h2>Current text</h2><p class="meta">Only one version is on record</p>{text}</article>')
    page(f"ncd/{new['id']}.html", f"{new['title']}: Medicare rule {new['id']}, what changed",
         f"Every version of Medicare national coverage rule {new['id']}, {new['title']}, compared word by word.",
         f"""<main class="rule"><div class="side"><h1>{escape(new["title"])}</h1>
<dl><dt>Rule</dt><dd>{new["id"]}, version {new["version"]}</dd><dt>Status</dt><dd>{escape(status({**new, "kind": "national"}, today)) or "Long-standing"}</dd>
{f'<dt>Contractors must apply it by</dt><dd>{nice(new["implementation"])}</dd>' if new["implementation"] else ""}
{f'<dt>Benefit</dt><dd>{escape(new["benefit"])}</dd>' if new["benefit"] else ""}</dl>
<p><a href="{escape(new["url"])}">Official page</a><br><a href="{REPO}/blob/main/rules/national/{new["id"]}.md">Full current text</a><br><a href="{REPO}/commits/main/rules/national/{new["id"]}.md">Git history</a></p></div>
<div>{"".join(parts)}</div></main>""")


def codes_html(title, tag, codes, hidden=0):
    """Codes that came or went. Long lists fold after twelve."""
    if not codes and not hidden:
        return ""
    rows = [f"<li><{tag}>{escape(code)}</{tag}> {escape(name)}</li>" for code, name in codes]
    if hidden:
        rows.append(f'<li class="count">{hidden} CPT {"code" if hidden == 1 else "codes"}, listed only on the <span>official page</span></li>')
    fold = f'<details><summary>{len(rows) - 12} more</summary><ul class="codes">{"".join(rows[12:])}</ul></details>' if len(rows) > 14 else ""
    return f'<h3>{title}</h3><ul class="codes">{"".join(rows[:12] if fold else rows)}</ul>{fold}'


def state_rule_page(changes, details, today):
    """All recorded updates of one state rule, newest first."""
    new, parts = changes[0], []
    for change in changes:
        detail = next(d for d in details if (d["version"], d["kind"]) == (change["version"], change["kind"]))
        note = "".join(f"<p>{escape(text)}</p>" for text in detail["note"])
        body = ""
        if "previous" in detail:
            body = "".join((
                codes_html("Diagnoses now covered", "ins", detail["covered_added"]),
                codes_html("Diagnoses no longer covered", "del", detail["covered_removed"]),
                codes_html("Diagnoses now listed as not covered", "ins", detail["denied_added"]),
                codes_html("Diagnoses no longer listed as not covered", "del", detail["denied_removed"]),
                codes_html("Billing codes added", "ins", detail["billing_added"], detail["hidden_added"]),
                codes_html("Billing codes removed", "del", detail["billing_removed"], detail["hidden_removed"]),
            ))
            body += "".join(f"<p>{escape(text)}</p>" for text in remarks(detail))
            if detail["lines"]:
                body += "<h3>Text</h3>" + "".join(
                    f'<p class="skip">{item} unchanged {"line" if item == 1 else "lines"}</p>' if kind == "skip" else line(kind, item) for kind, item in detail["lines"])
        elif change["kind"] == "updated":
            body = "" if detail.get("first") else "<p>Medicare no longer offers the version before this one, so there is no comparison.</p>"
        against = f" compared with {'the rule in force, ' if detail.get('replaces') else ''}version {detail['previous']}" if "previous" in detail else ""
        parts.append(f"""<article class="sheet" id="v{change["version"]}"><h2>{escape(change["what"])}</h2>
<p class="meta">{escape(". ".join(filter(None, [f"Posted {nice(change['posted'])}", status(change, today), f"Version {change['version']}{against}"])))}</p>
{f'<div class="note"><h3>Reason given by the contractor</h3>{note}</div>' if note else ""}
{body.replace("<span>official page</span>", f'<a href="{escape(change["official"])}">official page</a>')}</article>""")
    page(f"rule/{new['id']}.html", f"{new['title']} ({new['id']}): what changed",
         f"What changed in Medicare rule {new['id']}, {new['title']}: covered diagnoses, billing codes and wording, update by update.",
         f"""<main class="rule"><div class="side"><h1>{escape(new["title"])}</h1>
<dl><dt>Rule</dt><dd>{new["id"]}, version {new["version"]}</dd><dt>Status</dt><dd>{escape(status(new, today)) or "In effect"}</dd>
<dt>Contractor</dt><dd>{escape(new["contractor"])}</dd><dt>Applies in</dt><dd>{escape(", ".join(new["states"])) or "Not listed"}</dd></dl>
<p><a href="{escape(new["official"])}">Official page</a></p></div>
<div>{"".join(parts)}</div></main>""")


def feed(name, title, changes, today):
    items = "".join(f"""<item><title>{escape(c["title"])}</title><link>{escape(c["url"])}</link>
<guid isPermaLink="false">{c["id"]}-{c["version"]}-{c["kind"]}</guid>
<pubDate>{format_datetime(datetime.fromisoformat(c["posted"]).replace(tzinfo=timezone.utc))}</pubDate>
<description>{escape(". ".join(filter(None, [c["what"], f"Rule {c['id']}", status(c, today), place(c), c["contractor"]])))}</description></item>
""" for c in changes[:100])
    path = DOCS / f"feeds/{name}.xml"
    path.parent.mkdir(exist_ok=True)
    path.write_text(f'<?xml version="1.0" encoding="utf-8"?>\n<rss version="2.0"><channel><title>{escape(title)}</title>'
                    f"<link>{SITE}</link><description>Changes to Medicare coverage rules</description>\n{items}</channel></rss>\n")


def slug(state):
    return "-".join("".join(c if c.isalnum() else " " for c in state.lower()).split())


def main():
    today = date.today().isoformat()
    regional = json.loads((DATA / "changes.json").read_text())
    rules = {}
    for path in sorted(NATIONAL.glob("*.json"), key=lambda p: [int(n) for n in p.stem.split(".")]):
        rules[path.stem] = json.loads(path.read_text())
    details = {path.stem: json.loads(path.read_text()) for path in REGIONAL.glob("*.json")}
    regional = regional_changes(regional, details)
    changes = sorted(regional + national_changes(rules), key=lambda c: (c["posted"], c["id"], c["version"]), reverse=True)
    with (DATA / "rules.csv").open() as file:
        table = list(csv.DictReader(file))
    total = len(rules) + len({line["id"] for line in table})
    with (DOCS / "rules.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, COLUMNS, extrasaction="ignore", restval="", lineterminator="\n")
        writer.writeheader()
        writer.writerows({**versions[-1], "kind": "national", "contractor": "Medicare"} for versions in rules.values())
        writer.writerows(table)
    states = sorted({state for change in regional for state in change["states"]})
    (DOCS / "changes.json").write_text(json.dumps(changes, ensure_ascii=False, separators=(",", ":")) + "\n")

    index(changes, rules, total, states, today)
    for versions in rules.values():
        rule_page(versions, today)
    by_rule = {}
    for change in sorted(regional, key=lambda c: c["version"], reverse=True):
        by_rule.setdefault(change["id"], []).append(change)
    for rule, group in by_rule.items():
        state_rule_page(group, details[rule], today)
    page("national.html", "Medicare national coverage rules, every version compared",
         f"All {len(rules)} national coverage rules, with each version compared word by word.",
         f"""<main class="list"><h1>National rules</h1><p>These apply in every state. Open one to see what changed between versions.</p><ol class="log">{"".join(
             f'<li><span class="number">{v[-1]["id"]}</span><div><a href="ncd/{v[-1]["id"]}.html">{escape(v[-1]["title"])}</a></div><p class="when">{f"{len(v)} versions" if len(v) > 1 else "1 version"}</p></li>'
             for v in rules.values())}</ol></main>""")
    feed("all", "Medicare rule changes", changes, today)
    feed("national", "Medicare rule changes, national", [c for c in changes if c["kind"] == "national"], today)
    for state in states:
        feed(slug(state), f"Medicare rule changes, {state}", [c for c in changes if c["coverage"] is not False and (state in c["states"] or c["kind"] == "national")], today)
    page("feeds.html", "Get Medicare rule changes for your state", "RSS feeds of Medicare coverage rule changes for each state.",
         f"""<main class="list"><h1>Feeds</h1><p>Add one to a feed reader, Slack or Outlook to hear about each change. State feeds include national changes and leave out updates that changed no coverage text or codes.</p>
<ul class="feeds"><li><a href="feeds/all.xml">Everything</a></li><li><a href="feeds/national.xml">National only</a></li>{"".join(f'<li><a href="feeds/{slug(s)}.xml">{escape(s)}</a></li>' for s in states)}</ul></main>""")
    urls = ["", "national.html", "feeds.html"] + [f"ncd/{rule}.html" for rule in rules] + [f"rule/{rule}.html" for rule in by_rule]
    (DOCS / "sitemap.xml").write_text('<?xml version="1.0" encoding="utf-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                      + "".join(f"<url><loc>{SITE}{url}</loc></url>\n" for url in urls) + "</urlset>\n")
    print(len(changes), "changes,", len(rules), "national rules,", total, "rules in all")


if __name__ == "__main__":
    main()
