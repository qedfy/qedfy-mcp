"""qedfy_growth_advisor: pure conversion plan + reading the node's signed /v1/stats (monkeypatched, offline)."""
import hashlib, json
import qedfy_mcp.client as c


def test_growth_plan_zero_paid_flags_integration_friction():
    recs = c._growth_plan(0, 43, {"botA": 30, "botB": 13}, {"usdc": "1.5"})
    joined = " ".join(recs)
    assert "0/43" in joined and "0 оплат" in joined and "botA" in joined


def test_growth_plan_with_payments():
    recs = c._growth_plan(5, 20, None, {})
    assert any(("закрепляй" in r) or ("25.0%" in r) for r in recs)


def test_growth_advisor_reads_and_verifies_signed_stats(monkeypatch):
    PIN = "ab" * 32
    monkeypatch.setattr(c, "PIN", PIN)
    monkeypatch.setattr(c, "_pin", lambda: PIN)
    monkeypatch.setattr(c, "_verify", lambda sig, msg: True)
    stats = {"p1_enabled": True, "halted": False, "paid": 7, "offers": 100, "offers_by_client": {"x": 60, "y": 40}}
    h = hashlib.sha256(c.canonical({"domain": c.STATS_DOMAIN, "node_pubkey": PIN, "stats": stats})).hexdigest()
    s = {"node_pubkey": PIN, "stats": stats, "signed_sha256": h, "signature": "00"}
    monkeypatch.setattr(c, "http", lambda url, **k: (200, {}, json.dumps(s).encode()))
    monkeypatch.setattr(c, "check_safe_usdc", lambda a: {"usdc": "1.50", "address": a})
    out = c.growth_advisor()
    assert out["signed_stats"]["paid_calls_total"] == 7
    assert out["signed_stats"]["offers_total"] == 100
    assert out["safe_usdc"]["usdc"] == "1.50"
    assert any("Конверсия" in p for p in out["plan"])
