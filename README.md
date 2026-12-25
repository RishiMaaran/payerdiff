# payerdiff

[![The payerdiff site, with a changed Medicare rule marked up word by word](preview.png)](https://rishimaaran.github.io/payerdiff/)

**[rishimaaran.github.io/payerdiff](https://rishimaaran.github.io/payerdiff/)** shows what changed in Medicare's coverage rules, for every state, updated every day.

Medicare keeps about 3,500 coverage rules, proposals and billing articles, and they change all year. A clinic that misses a change can have its claims denied. Medicare's own site lists recent updates and can email you about rules you follow. What I could not find there is which words changed, so this shows you.

## What you get

- **National rules, word by word.** Each version compared with the one before it. [Heart valve replacement](https://rishimaaran.github.io/payerdiff/ncd/20.32.html) is a good example: it was rewritten in 2026.
- **Regional rules, by state.** Every update, retirement and proposal from the last year, with the date it starts and a link to the official page.
- **A feed for each state** for [a feed reader, Slack or Outlook](https://rishimaaran.github.io/payerdiff/feeds.html).
- **Medicare in git.** Each national rule is a text file in [`rules/national`](rules/national), and each version is a commit, so this works:

```bash
git log -p --word-diff rules/national/20.32.md
git blame rules/national/220.6.17.md
```

The commits for old versions carry the date the version took effect, starting in 1970 because git cannot go earlier.

## Use it from code

The command line needs Python 3.11 and nothing else:

```bash
uvx --from git+https://github.com/RishiMaaran/payerdiff payerdiff changes --state TX --upcoming
uvx --from git+https://github.com/RishiMaaran/payerdiff payerdiff diff 20.32
```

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

Or read the files. No key, no limit:

| File | What is in it |
|---|---|
| [`changes.json`](https://rishimaaran.github.io/payerdiff/changes.json) | Every change, newest first |
| [`rules.csv`](https://rishimaaran.github.io/payerdiff/rules.csv) | Every rule on Medicare's lists now, with states and dates |
| `data/national/20.32.json` | All versions of one national rule, full text |

## What it does not do

- **Regional text is not compared.** Medicare only gives that text after you accept the licences for CPT, CDT and UB-04 billing codes, which forbid republishing. You get the dates, the states and the link.
- **CPT and CDT codes are removed** and show as `[code]`. They belong to the American Medical Association and the American Dental Association.
- **An update can be tiny.** Medicare also posts a new version to fix a typo.
- **Traditional Medicare only.** Not Medicare Advantage plans, Medicaid or private insurers.
- It is not billing, legal or medical advice, and CMS does not run or endorse it. Check the official page before you bill or appeal.

## How it works

A GitHub Action reads the public [Medicare Coverage API](https://api.coverage.cms.gov/docs/) each morning, writes the files and commits what changed. Regional rules arrive about once a week, because that is how often Medicare publishes them. If Medicare's list comes back much shorter than the day before, the run stops and nothing is changed.

```bash
python3 -m payerdiff.update   # fetch, about 4 minutes the first time
python3 -m payerdiff.site     # build docs/
python3 -m unittest discover tests
```

Found a wrong comparison? [Open an issue](https://github.com/RishiMaaran/payerdiff/issues) with the rule number.

MIT licence for the code. The rule text is a work of the US government. Fonts are Public Sans and Source Serif 4, both under the SIL Open Font License.
