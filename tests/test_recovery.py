"""0.1.5: on BLOCK, guard_payout and check_horizon carry a client-computed `recovery.max_safe_payout` (no auto-splitting)."""
import qedfy_mcp.client as c


def _canned(verdict):
    def fake_check(body, wait_s=60):
        return {"verdict": verdict, "result": {"verdict": verdict},
                "receipt_hex": "00" * 332, "receipt_sha256": "ab" * 32,
                "request": body.decode() if isinstance(body, (bytes, bytearray)) else body,
                "receipt": {"amount": 250000}}
    return fake_check


def test_guard_payout_block_has_recovery(monkeypatch):
    monkeypatch.setattr(c, "check", _canned("BLOCK"))
    out = c.guard_payout(reserve=100, floor=90, payout=50)
    assert out["decision"] == "DO_NOT_EXECUTE" and out["verdict"] == "BLOCK"
    assert out["recovery"]["max_safe_payout"] == 10          # reserve - floor
    assert out["recovery"]["client_computed"] is True and out["recovery"]["charged"] is False


def test_guard_payout_allow_has_no_recovery(monkeypatch):
    monkeypatch.setattr(c, "check", _canned("ALLOW"))
    out = c.guard_payout(reserve=100, floor=10, payout=20)
    assert out["decision"] == "EXECUTE_IF_YOUR_POLICY_ALLOWS" and "recovery" not in out


def test_check_horizon_block_recovery_respects_stress(monkeypatch):
    monkeypatch.setattr(c, "check", _canned("BLOCK"))
    # one obligation: net outflow 30 before any inflow; floor 10, reserve 100
    out = c.check_horizon(reserve=100, floor=10, payout=80, obligations=[{"outflow": 30, "inflow": 0}], haircuts_bps=[0])
    assert out["verdict"] == "BLOCK"
    # peak tail cumulative = 30 → max safe first-step payout = 100 - 10 - 30 = 60
    assert out["recovery"]["max_safe_payout"] == 60


def test_check_horizon_allow_has_no_recovery(monkeypatch):
    monkeypatch.setattr(c, "check", _canned("ALLOW"))
    out = c.check_horizon(reserve=100, floor=10, payout=5, obligations=[{"outflow": 1, "inflow": 0}], haircuts_bps=[0])
    assert "recovery" not in out
