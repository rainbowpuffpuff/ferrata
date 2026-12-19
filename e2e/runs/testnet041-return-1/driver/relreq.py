"""relreq.py CALLDATA: the vault's ReleaseRequest in a `release((address,uint8,address,address,uint256,bytes32,bytes32),bytes)`
call (selector 0x772e8c8f, `cast sig`), as JSON: token, denomIndex, recipient, relayer, relayFee (wei), burnRoot,
nullifier, and the seal's length in bytes. Exit 1 if the calldata is not such a call."""
import json, sys

d = bytes.fromhex(sys.argv[1].strip().removeprefix("0x"))
if d[:4] != bytes.fromhex("772e8c8f") or len(d) < 4 + 9 * 32:
    sys.exit("not a release(ReleaseRequest, bytes) call")
w = [d[4 + 32 * i: 4 + 32 * (i + 1)] for i in range((len(d) - 4) // 32)]
u = lambda b: int.from_bytes(b, "big")
a = lambda b: "0x" + b[12:].hex()
off = u(w[7])
n = u(d[4 + off: 4 + off + 32])
print(json.dumps({"token": a(w[0]), "denomIndex": u(w[1]), "recipient": a(w[2]), "relayer": a(w[3]), "relayFee": u(w[4]),
                  "burnRoot": "0x" + w[5].hex(), "nullifier": "0x" + w[6].hex(), "sealBytes": n}, indent=1))
