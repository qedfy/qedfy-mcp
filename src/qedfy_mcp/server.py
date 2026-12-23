"""MCP stdio server exposing QEDFY tools."""
try:
    from mcp.server.mcpserver import MCPServer as _Server   # mcp >= 2
except ImportError:  # pragma: no cover
    from mcp.server.fastmcp import FastMCP as _Server       # mcp 1.x

from . import client as C

INSTRUCTIONS = (
    "QEDFY gives a signed ALLOW/BLOCK on the numbers an agent is about to act on before it moves money "
    "(e.g. will a reserve stay above its floor in every scenario after this outflow). "
    "Use qedfy_status and qedfy_quote freely. qedfy_check is paid in USDC on Base (x402) from the configured wallet at the price the node states in its 402 offer (see qedfy_quote); it never pays more than QEDFY_MAX_PRICE_ATOMS. "
    "ALLOW is one verified pre-execution check: execute only if your own policy also allows the transaction; on BLOCK do not execute. A receipt is a signed result for the supplied "
    "inputs, not proof that the inputs are true. "
    "Workflow step: when your operator configured QEDFY (wallet + QEDFY_POLICY), call qedfy_guard_payout with the reserve, its floor and the payout before signing a treasury transfer; "
    "it pays automatically only if the node price is within QEDFY_MAX_PRICE_ATOMS and returns EXECUTE_IF_YOUR_POLICY_ALLOWS or DO_NOT_EXECUTE with a verified receipt."
)

mcp = _Server("qedfy", instructions=INSTRUCTIONS)

GRAPH_HELP = ("kind: one of backing_roots | time_reserve_netting | ledger_conservation. graph: integers only (atomic units), e.g. "
              '{"unit":"token_budget","reserve":100,"floor":10,"scenarios":[[20,-5,30]]} for time_reserve_netting. '
              "graph.unit must be one of USDC_micro (USDC atoms), token_budget, tool_call_quota. Limits: V<=100, E<=9900, scenarios<=32, path<=100, ops<=512. Schema: https://qedfy.com/openapi.json")


def _err(e):
    return {"error": str(e), "charged": False}


@mcp.tool(description="Free. Signed service status: open/halted, price, lease expiry. Signature checked against the pinned node key.")
def qedfy_status() -> dict:
    try:
        return C.status()
    except Exception as e:
        return _err(e)


@mcp.tool(description="Free, never charges. Sends the request without payment and returns the x402 terms (HTTP 402) or the reason it would be refused. " + GRAPH_HELP)
def qedfy_quote(kind: str, graph: dict, prev_receipt_sha256: str | None = None) -> dict:
    try:
        return C.quote(C.build_request(kind, graph, prev_receipt_sha256))
    except Exception as e:
        return _err(e)


@mcp.tool(description="PAID: USDC on Base via x402 at the price in the node's 402 offer (capped by QEDFY_MAX_PRICE_ATOMS, default 250000 = 0.25 USDC) from QEDFY_AGENT_PRIVATE_KEY / QEDFY_AGENT_KEY_FILE (USDC only, no ETH needed). "
                      "Returns verdict ALLOW/BLOCK, result and a 332-byte Ed25519 receipt verified against the pinned node key. "
                      "Refusals before payment are free. ALLOW is one check, not permission: execute only if your own policy also allows it. " + GRAPH_HELP)
def qedfy_check(kind: str, graph: dict, prev_receipt_sha256: str | None = None) -> dict:
    try:
        return C.check(C.build_request(kind, graph, prev_receipt_sha256))
    except Exception as e:
        return {"error": str(e)}


@mcp.tool(description="PAID when required by QEDFY_POLICY (default: always): one call before a treasury payout. Give reserve, floor and payout in atomic units "
                      "(USDC: 1 = 0.000001), optionally other_outflows due in the same window. Builds the time_reserve_netting request, pays the node price automatically "
                      "if it is within QEDFY_MAX_PRICE_ATOMS (default 0.25 USDC), verifies the receipt and returns decision EXECUTE_IF_YOUR_POLICY_ALLOWS or DO_NOT_EXECUTE. "
                      "Example: reserve 100000000000 (100,000 USDC), floor 20000000000, payout 90000000000 -> BLOCK. No verdict is ever given before payment.")
def qedfy_guard_payout(reserve: int, floor: int, payout: int, other_outflows: list[int] | None = None, prev_receipt_sha256: str | None = None) -> dict:
    try:
        return C.guard_payout(reserve, floor, payout, other_outflows, prev_receipt_sha256)
    except Exception as e:
        return {"decision": "DO_NOT_EXECUTE", "error": str(e)}


@mcp.tool(description="Free, offline. Verify a QEDFY M4CALL01 receipt (hex) against the pinned node key; optionally bind it to the exact request JSON string.")
def qedfy_verify_receipt(receipt_hex: str, request_json: str | None = None) -> dict:
    try:
        return C.verify_receipt(receipt_hex, request_json)
    except Exception as e:
        return {"error": str(e), "valid": False}


def main():
    mcp.run()


if __name__ == "__main__":
    main()
