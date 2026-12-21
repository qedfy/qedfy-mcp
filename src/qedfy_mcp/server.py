"""MCP stdio server exposing QEDFY tools."""
try:
    from mcp.server.mcpserver import MCPServer as _Server   # mcp >= 2
except ImportError:  # pragma: no cover
    from mcp.server.fastmcp import FastMCP as _Server       # mcp 1.x

from . import client as C

INSTRUCTIONS = (
    "QEDFY gives a signed ALLOW/BLOCK on the numbers an agent is about to act on before it moves money "
    "(e.g. will a reserve stay above its floor in every scenario after this outflow). "
    "Use qedfy_status and qedfy_quote freely. qedfy_check costs 0.25 USDC on Base (x402) from the configured wallet. "
    "Proceed only on ALLOW with a verified receipt; on BLOCK do not execute. A receipt is a signed result for the supplied "
    "inputs, not proof that the inputs are true."
)

mcp = _Server("qedfy", instructions=INSTRUCTIONS)

GRAPH_HELP = ("kind: one of backing_roots | time_reserve_netting | ledger_conservation. graph: integers only (atomic units), e.g. "
              '{"unit":"token_budget","reserve":100,"floor":10,"scenarios":[[20,-5,30]]} for time_reserve_netting. '
              "Limits: V<=100, E<=9900, scenarios<=32, path<=100, ops<=512. Schema: https://qedfy.github.io/openapi.json")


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


@mcp.tool(description="PAID: 0.25 USDC on Base via x402 from QEDFY_AGENT_PRIVATE_KEY / QEDFY_AGENT_KEY_FILE (USDC only, no ETH needed). "
                      "Returns verdict ALLOW/BLOCK, result and a 332-byte Ed25519 receipt verified against the pinned node key. "
                      "Refusals before payment are free. Execute the transaction only on ALLOW. " + GRAPH_HELP)
def qedfy_check(kind: str, graph: dict, prev_receipt_sha256: str | None = None) -> dict:
    try:
        return C.check(C.build_request(kind, graph, prev_receipt_sha256))
    except Exception as e:
        return {"error": str(e)}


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
