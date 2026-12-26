# payerdiff

[![The payerdiff site, listing diagnoses that a Medicare rule no longer covers](preview.png)](https://rishimaaran.github.io/payerdiff/)

**[rishimaaran.github.io/payerdiff](https://rishimaaran.github.io/payerdiff/)** shows which Medicare updates change what is covered, for every state, updated every day.

Medicare keeps about 3,500 coverage rules and billing articles, and its contractors post dozens of updates a week. Nearly half of the state updates change nothing about coverage: a yearly review, a company name, a broken link. Medicare lists them all the same way. A clinic that misses one that matters can have its claims denied.

So each update is compared with the version before it, and you see what it did. For example, in Florida, Puerto Rico and the Virgin Islands, Medicare cut the diagnoses that qualify for a [trigger point injection](https://rishimaaran.github.io/payerdiff/rule/A57114.html#v21) from 213 to 2. The note on that update says only this:

> Article posted for notice on 07/23/2026 to become effective on 09/06/2026. Draft article posted on 02/19/2026.

## What you get

- **Diagnosis and billing codes that came or went**, by name, for every state rule updated since January 2026.
- **The words that changed**, marked in the text, for state and national rules.
- **The contractor's own reason** for each update.
- **Search by code.** Type `J0897` or `C61` to see the updates that touch it. Several codes work too, and the page address keeps your search, so a bookmark is a watch list.
- **A feed for each state** for [a feed reader, Slack or Outlook](https://rishimaaran.github.io/payerdiff/feeds.html), without the updates that changed nothing.
- **National rules in git.** Each one is a file in [`rules/national`](rules/national), and each version is a commit:

```bash
git log -p --word-diff rules/national/20.32.md
git blame rules/national/220.6.17.md
```

The commits for old versions carry the date the version took effect, starting in 1970 because git cannot go earlier.

## Use it from code

The command line needs Python 3.11 and nothing else:

```bash
uvx --from git+https://github.com/RishiMaaran/payerdiff payerdiff changes --state TX --upcoming
uvx --from git+https://github.com/RishiMaaran/payerdiff payerdiff changes --code J0897,J3489 --days 180
uvx --from git+https://github.com/RishiMaaran/payerdiff payerdiff diff A56691
```

### Look up CPT codes

CPT codes belong to the American Medical Association, so they are not on the site. Medicare does share them for your own use. This reads them to your computer once, and then `--code` takes CPT codes too:

```bash
uvx --from git+https://github.com/RishiMaaran/payerdiff payerdiff index --accept-licence
uvx --from git+https://github.com/RishiMaaran/payerdiff payerdiff changes --code 20552 --state FL --days 365
```

### For AI agents

As an MCP server, so Claude or another agent can look rules up instead of guessing:

```json
{
  "mcpServers": {
    "payerdiff": {
      "command": "uvx",
      "args": ["--from", "payerdiff[mcp] @ git+https://github.com/RishiMaaran/payerdiff", "payerdiff", "mcp"]
    }
  }
}
```

### Files

No key, no limit:

| File | What is in it |
|---|---|
| [`changes.json`](https://rishimaaran.github.io/payerdiff/changes.json) | Every update, newest first. `coverage` is `false` if nothing about coverage changed, `null` if there was no earlier version to compare |
| [`rules.csv`](https://rishimaaran.github.io/payerdiff/rules.csv) | Every rule on Medicare's lists now, with states and dates |
| `data/regional/A56691.json` | What each update to one state rule changed |
| `data/national/20.32.json` | All versions of one national rule, full text |
| [`data/codes.json`](https://rishimaaran.github.io/payerdiff/data/codes.json) | Which rules hold each public billing code |

## What it does not do

- **CPT and CDT codes show as `[code]`**, and only their number is given when some come or go. The official page has them.
- **Some parts are not compared:** bill types and revenue codes (their owner does not allow sharing), the evidence section, and new wording for a code's name.
- **"Changes 1 line of text" can be a typo fix.** It says that the text changed, not that the change matters.
- **Traditional Medicare only.** Not Medicare Advantage plans, Medicaid or private insurers.
- It is not billing, legal or medical advice, and CMS does not run or endorse it. Check the official page before you bill or appeal.

## How it works

A GitHub Action reads the [Medicare Coverage API](https://api.coverage.cms.gov/docs/) each morning, compares what is new, writes the files and commits them. No AI is involved: the comparison is plain code, so the same update always gives the same answer. State rules arrive about once a week, because that is how often Medicare publishes them. If Medicare's list comes back much shorter than the day before, the run stops and nothing is changed.

```bash
python3 -m payerdiff.update   # fetch what is new
python3 -m payerdiff.site     # build docs/
python3 -m unittest discover tests
```

Found a wrong comparison? [Open an issue](https://github.com/RishiMaaran/payerdiff/issues) with the rule number.

MIT licence for the code. The rule text is a work of the US government. Fonts are Public Sans and Source Serif 4, both under the SIL Open Font License.
