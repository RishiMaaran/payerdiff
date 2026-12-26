"""Command line: payerdiff changes, rules, show, diff, index, mcp."""
import argparse
import json
import sys
import urllib.error

from . import query

KINDS = ["national", "updated", "proposed", "retired"]


def main():
    parser = argparse.ArgumentParser(prog="payerdiff", description="See what changed in Medicare's coverage rules.")
    commands = parser.add_subparsers(dest="command", required=True)
    changes = commands.add_parser("changes", help="list recent changes")
    changes.add_argument("search", nargs="*", help="words in the title, company or rule number")
    changes.add_argument("--state", default="", help="state name or postal code; national changes are included")
    changes.add_argument("--days", type=int, default=30)
    changes.add_argument("--kind", default="", choices=KINDS)
    changes.add_argument("--upcoming", action="store_true", help="only rules that have not started yet")
    changes.add_argument("--code", default="", help="billing codes, separated by commas, such as J0897,20552")
    changes.add_argument("--all", action="store_true", help="also list updates that changed no coverage text or codes")
    changes.add_argument("--json", action="store_true")
    rules = commands.add_parser("rules", help="find rules")
    rules.add_argument("search", nargs="*")
    rules.add_argument("--state", default="")
    rules.add_argument("--code", default="", help="a billing code, such as J0897")
    rules.add_argument("--json", action="store_true")
    commands.add_parser("show", help="print the current text of a national rule").add_argument("rule")
    diff = commands.add_parser("diff", help="show what changed in a rule, such as 20.32 or A56691")
    diff.add_argument("rule")
    diff.add_argument("old", type=int, nargs="?", default=0)
    diff.add_argument("new", type=int, nargs="?", default=0)
    index = commands.add_parser("index", help="read CPT codes from CMS to this computer, so --code works with them")
    index.add_argument("--accept-licence", action="store_true", help="accept the CPT, CDT and UB-04 licence")
    commands.add_parser("mcp", help="run as an MCP server for AI agents")
    args = parser.parse_args()
    try:
        if args.command == "mcp":
            from .mcp import server
            server.run()
        elif args.command == "index":
            if not args.accept_licence:
                sys.exit("CMS shares CPT, CDT and UB-04 codes for personal or internal use only, not for resale or publishing.\n"
                         "Read the terms at https://api.coverage.cms.gov/v1/metadata/license-agreement, then add --accept-licence.")
            print("Reading about 3,000 rules from CMS. The first time takes several minutes.", file=sys.stderr)
            total, new = query.build_index()
            print(f"{total} rules, {new} read now, saved in {query.LOCAL}")
        elif args.command == "show":
            print(query.text(args.rule))
        elif args.command == "diff":
            print(query.diff(args.rule, args.old, args.new))
        else:
            search = " ".join(args.search)
            if args.command == "changes":
                found = query.changes(args.state, args.days, args.kind, search, args.upcoming, args.code, args.all)
            else:
                found = query.rules(search, args.state, args.code)
            if args.json:
                print(json.dumps(found, ensure_ascii=False, indent=1))
            else:
                for row in found:
                    print(f"{row['posted'] or '':10}  {row['kind']:8}  {row['id']:8}  effective {row['effective'] or 'no date':10}  {row['title']}{': ' + row['what'] if 'what' in row else ''}")
                print(f"{len(found)} found", file=sys.stderr)
    except query.NotFound as error:
        sys.exit(str(error))
    except urllib.error.URLError as error:
        sys.exit(f"Could not read {query.SOURCE}: {error}")
    except BrokenPipeError:
        sys.stderr.close()


if __name__ == "__main__":
    main()
