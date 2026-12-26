"""MCP server, so an AI agent can check Medicare rules instead of guessing. Needs the 'mcp' extra."""
try:
    from mcp.server.mcpserver import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError
except ImportError:
    raise SystemExit("The MCP server needs one more package: pip install 'payerdiff[mcp]'") from None

from functools import wraps

from . import query

server = MCPServer("payerdiff", instructions="Medicare coverage rules and what changed in them. Give the user the url of each rule you rely on.")
LIMIT = 50


def _page(found):
    """Long state lists become a count, so 50 results do not flood the agent. It can filter by state instead."""
    results = []
    for row in found[:LIMIT]:
        states = row["states"] if isinstance(row["states"], list) else [s for s in row["states"].split("; ") if s]
        results.append({**row, "states": states if len(states) <= 5 else f"{len(states)} states and territories"})
    return {"total": len(found), "shown": len(results), "results": results}


def tool(function):
    """Register a tool whose 'not found' messages reach the agent, so it can correct itself."""
    @wraps(function)
    def run(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except query.NotFound as error:
            raise ToolError(str(error)) from None

    return server.tool()(run)


@tool
def medicare_changes(state: str = "", days: int = 30, kind: str = "", search: str = "", upcoming: bool = False, code: str = "", everything: bool = False) -> dict:
    """List recent changes to Medicare coverage rules, newest first.

    state: name or postal code, such as Texas or TX. National changes are always included.
    kind: national, updated, proposed or retired. Leave empty for all.
    upcoming: only rules whose start date is still ahead.
    code: billing codes separated by commas, such as J0897. CPT codes work after the user has run 'payerdiff index'.
    everything: also list updates that changed no coverage text or codes. They are left out by default.
    'what' says what each update did; use medicare_diff for the details.
    """
    return _page(query.changes(state, days, kind, search, upcoming, code, everything))


@tool
def medicare_rules(search: str = "", state: str = "", code: str = "") -> dict:
    """Find Medicare coverage rules by words in the title or by billing code. Gives rule number, dates, states and the official link."""
    return _page(query.rules(search, state, code))


@tool
def national_rule(rule: str) -> str:
    """Current text of a national coverage rule, by number such as 20.32."""
    return query.text(rule)


@tool
def medicare_diff(rule: str, old: int = 0, new: int = 0) -> str:
    """What changed in a rule, such as 20.32 (national), A56691 or L33912 (state): [-removed-] and {+added+}.

    National rules: compares the last two versions unless old and new are given.
    State rules: shows the latest update that changed coverage, or update number 'new', with diagnosis and billing codes added or removed.
    """
    return query.diff(rule, old, new)
