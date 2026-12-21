"""M4CALL01 receipt: fixed 268-byte body + 64-byte Ed25519 signature = 332 bytes (public format)."""
import struct

DOMAIN = b"M4-CALL-v1\0\0\0\0\0\0"
BODY = struct.Struct(">16sQ32s32s32s20s32sQ32sQQBB6x32s")
SIZE = 332
ST_L2 = 1
VERDICTS = {1: "ALLOW", 2: "BLOCK", 3: "INVALID"}
assert BODY.size == 268


def parse(frame: bytes) -> dict:
    if len(frame) != SIZE:
        raise ValueError("M4CALL01 length")
    (dom, chain, sid, rq, rs, payer, tx, block, bh, amount, issued, st, vd, pol) = BODY.unpack(frame[:268])
    if dom != DOMAIN or st != ST_L2 or vd not in VERDICTS:
        raise ValueError("M4CALL01 domain/status")
    return {"chain": chain, "service_id": sid.hex(), "req_sha256": rq.hex(), "result_sha256": rs.hex(),
            "payer": "0x" + payer.hex(), "tx_hash": "0x" + tx.hex(), "block": block, "block_hash": "0x" + bh.hex(),
            "amount": amount, "issued": issued, "payment_status": "L2_INCLUDED_UNFINALIZED", "verdict": VERDICTS[vd],
            "policy_sha256": pol.hex(), "body": frame[:268], "sig": frame[268:]}
