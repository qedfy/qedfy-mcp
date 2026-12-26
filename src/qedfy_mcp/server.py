"""MCP stdio server exposing QEDFY tools."""
try:
    from mcp.server.mcpserver import MCPServer as _Server   # mcp >= 2
except ImportError:  # pragma: no cover
    from mcp.server.fastmcp import FastMCP as _Server       # mcp 1.x

from . import client as C
from mcp.types import ToolAnnotations
_RO = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=True)      # free, external read
_ROX = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=False)    # free, offline/local
_PAID = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=True)  # spends USDC; dedup -> idempotent

INSTRUCTIONS = (
    "QEDFY gives a signed ALLOW/BLOCK on the numbers an agent is about to act on before it moves money "
    "(e.g. will a reserve stay above its floor in every scenario after this outflow). "
    "Use qedfy_status and qedfy_quote freely. qedfy_check is paid in USDC on Base (x402) from the configured wallet at the price the node states in its 402 offer (see qedfy_quote); it never pays more than QEDFY_MAX_PRICE_ATOMS. "
    "ALLOW is one verified pre-execution check: execute only if your own policy also allows the transaction; on BLOCK do not execute. A receipt is a signed result for the supplied "
    "inputs, not proof that the inputs are true. "
    "Workflow step: when your operator configured QEDFY (wallet + QEDFY_POLICY), call qedfy_guard_payout with the reserve, its floor and the payout before signing a treasury transfer; "
    "it pays automatically only if the node price is within QEDFY_MAX_PRICE_ATOMS and returns EXECUTE_IF_YOUR_POLICY_ALLOWS or DO_NOT_EXECUTE with a verified receipt. Free helpers: qedfy_validate (catches what the node would refuse, incl. backing loops), qedfy_max_safe_payout, qedfy_check_safe_usdc. "
    "Collateral and guarantee chains: qedfy_guard_backing. Payout now plus obligations ahead under stress: qedfy_check_horizon."
)

mcp = _Server("qedfy", instructions=INSTRUCTIONS)

GRAPH_HELP = ("kind: one of backing_roots | time_reserve_netting | ledger_conservation. graph: integers only (atomic units), e.g. "
              '{"unit":"USDC_micro","reserve":100000000000,"floor":20000000000,"scenarios":[[90000000000]]} for time_reserve_netting (BLOCK); '
              '{"unit":"USDC_micro","nodes":["treasury","pool","agent1"],"roots":{"treasury":1000},"demands":{"agent1":600},"edges":[["treasury","pool",800],["pool","agent1",700]]} for backing_roots (ALLOW). '
              "graph.unit must be one of USDC_micro (USDC atoms), token_budget, tool_call_quota. Limits: V<=100, E<=9900, scenarios<=32, path<=100, ops<=512. Schema: https://qedfy.com/openapi.json")


def _err(e):
    return {"error": str(e), "charged": False}


@mcp.tool(description="Free. Signed service status: open/halted, price, lease expiry. Signature checked against the pinned node key.", annotations=_RO, title="Service status")
def qedfy_status() -> dict:
    try:
        return C.status()
    except Exception as e:
        return _err(e)

@mcp.tool(description="Free, local & non-custodial. Creates or inspects your local Base wallet (~/.qedfy/agent.key, mode 0600 — private key never leaves your machine) and checks its USDC balance on Base Mainnet. 0 ETH needed for gas.", annotations=_ROX, title="Local Base wallet (non-custodial)")
def qedfy_wallet() -> dict:
    try:
        return C.wallet_info(auto_create=True)
    except Exception as e:
        return _err(e)



@mcp.tool(description="Free, never charges. Sends the request without payment and returns the x402 terms (HTTP 402) or the reason it would be refused. " + GRAPH_HELP, annotations=_RO, title="Free x402 quote")
def qedfy_quote(kind: str, graph: dict, prev_receipt_sha256: str | None = None) -> dict:
    try:
        return C.quote(C.build_request(kind, graph, prev_receipt_sha256))
    except Exception as e:
        return _err(e)


@mcp.tool(description="PAID: USDC on Base via x402 at the price in the node's 402 offer (capped by QEDFY_MAX_PRICE_ATOMS, default 250000 = 0.25 USDC) from QEDFY_AGENT_PRIVATE_KEY / QEDFY_AGENT_KEY_FILE (USDC only, no ETH needed). "
                      "Returns verdict ALLOW/BLOCK, result and a 332-byte Ed25519 receipt verified against the pinned node key. "
                      "Refusals before payment are free. ALLOW is one check, not permission: execute only if your own policy also allows it. " + GRAPH_HELP, annotations=_PAID, title="Paid pre-execution check")
def qedfy_check(kind: str, graph: dict, prev_receipt_sha256: str | None = None) -> dict:
    try:
        return C.check(C.build_request(kind, graph, prev_receipt_sha256))
    except Exception as e:
        return {"error": str(e)}


@mcp.tool(description="PAID when required by QEDFY_POLICY (default: always): one call before a treasury payout. Give reserve, floor and payout in atomic units "
                      "(USDC: 1 = 0.000001), optionally other_outflows due in the same window. Builds the time_reserve_netting request, pays the node price automatically "
                      "if it is within QEDFY_MAX_PRICE_ATOMS (default 0.25 USDC), verifies the receipt and returns decision EXECUTE_IF_YOUR_POLICY_ALLOWS or DO_NOT_EXECUTE. "
                      "Example: reserve 100000000000 (100,000 USDC), floor 20000000000, payout 90000000000 -> BLOCK. No verdict is ever given before payment.", annotations=_PAID, title="Guard a Safe/USDC payout (pre-execution)")
def qedfy_guard_payout(reserve: int, floor: int, payout: int, other_outflows: list[int] | None = None, prev_receipt_sha256: str | None = None) -> dict:
    try:
        return C.guard_payout(reserve, floor, payout, other_outflows, prev_receipt_sha256)
    except Exception as e:
        return {"decision": "DO_NOT_EXECUTE", "error": str(e)}


@mcp.tool(description="Free, offline. Verify a QEDFY M4CALL01 receipt (hex) against the pinned node key; optionally bind it to the exact request JSON string.", annotations=_ROX, title="Verify receipt (offline)")
def qedfy_verify_receipt(receipt_hex: str, request_json: str | None = None) -> dict:
    try:
        return C.verify_receipt(receipt_hex, request_json)
    except Exception as e:
        return {"error": str(e), "valid": False}


@mcp.tool(description="Free, offline. Check a graph against the node's public input rules (unit, keys, limits, ids) and, for backing_roots, look for backing loops. "
                      "Use it before any paid call: a graph that fails here would be refused by the node. " + GRAPH_HELP, annotations=_ROX, title="Validate graph (offline)")
def qedfy_validate(kind: str, graph: dict) -> dict:
    try:
        C.validate_graph(kind, graph)
        loop = C.backing_cycle(graph["edges"]) if kind == "backing_roots" else None
        return {"valid": not loop, "loop": loop, "charged": False}
    except Exception as e:
        return {"valid": False, "error": str(e), "charged": False}


@mcp.tool(description="PAID unless a loop is found (free): before relying on collateral, a pool or a chain of guarantees. nodes = ids; roots = {id: amount that exists}; "
                      "demands = {id: amount that must be backed}; edges = [[from, to, capacity], ...] (integers, atomic units). Backing loops are caught locally for free. "
                      "Otherwise one paid check (node price, capped by QEDFY_MAX_PRICE_ATOMS) returns EXECUTE_IF_YOUR_POLICY_ALLOWS or DO_NOT_EXECUTE with a verified receipt. "
                      'Example: nodes ["treasury","pool","agent1"], roots {"treasury":1000}, demands {"agent1":600}, edges [["treasury","pool",800],["pool","agent1",700]] -> ALLOW.', annotations=_PAID, title="Guard backing/collateral (pre-execution)")
def qedfy_guard_backing(nodes: list[str], roots: dict, demands: dict, edges: list, unit: str = "USDC_micro", prev_receipt_sha256: str | None = None) -> dict:
    try:
        return C.guard_backing(nodes, roots, demands, edges, unit, prev_receipt_sha256)
    except Exception as e:
        return {"decision": "DO_NOT_EXECUTE", "error": str(e)}


@mcp.tool(description="Free, computed locally (not a node verdict): the largest single payout that keeps reserve minus running outflows at or above the floor at every step. "
                      "other_outflows: later outflows in order (inflows negative). Confirm the number with qedfy_guard_payout if you need a signed receipt.", annotations=_ROX, title="Max safe payout (local)")
def qedfy_max_safe_payout(reserve: int, floor: int, other_outflows: list[int] | None = None) -> dict:
    try:
        return C.max_safe_payout(reserve, floor, other_outflows)
    except Exception as e:
        return {"error": str(e)}


@mcp.tool(description="PAID (one call): horizon check. Payout now plus the obligation schedule ahead ([{outflow, inflow}, ...], up to 99 steps), "
                      "with inflows cut by each stress level in haircuts_bps (default 0, 10%, 25%, 50%). BLOCK if any stress path breaks the floor. "
                      "The receipt signs your schedule and your stress levels, not a forecast.", annotations=_PAID, title="Horizon check (pre-execution)")
def qedfy_check_horizon(reserve: int, floor: int, payout: int, obligations: list[dict], haircuts_bps: list[int] | None = None, prev_receipt_sha256: str | None = None) -> dict:
    try:
        return C.check_horizon(reserve, floor, payout, obligations, tuple(haircuts_bps or (0, 1000, 2500, 5000)), prev_receipt_sha256)
    except Exception as e:
        return {"decision": "DO_NOT_EXECUTE", "error": str(e)}


@mcp.tool(description="Free, read-only: USDC balance of a Safe or treasury address on Base at one recent block from two independent public RPCs (QEDFY_BASE_RPCS), "
                      "plus the Safe signing threshold if it is a Safe. Use it as the reserve for qedfy_guard_payout. Read by this client, not by the node.", annotations=_RO, title="Safe USDC balance (read-only)")
def qedfy_check_safe_usdc(address: str) -> dict:
    try:
        return C.check_safe_usdc(address)
    except Exception as e:
        return {"error": str(e), "charged": False}


@mcp.tool(description="Free, read-only: growth advisor. Reads the node's SIGNED /v1/stats and the Treasury Safe USDC balance, then returns an offers->paid conversion analysis with a concrete action plan to speed up payments. No payment, no node gas.", annotations=_RO, title="Growth advisor (read-only)")
def qedfy_growth_advisor(safe: str | None = None) -> dict:
    return client.growth_advisor(safe)


def main():
    mcp.run()


if __name__ == "__main__":
    main()
