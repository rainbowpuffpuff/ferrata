"""relcheck.py JOURNAL_HEX_FILE REQUEST_JSON VAULT: a release proof's journal (11 words: domain, chain id, vault,
lezConfigId, burnRoot, NOut, token, amount, recipient, relayer, relayFee; FerrataVault._releaseDigest) against the
request the calldata carries (relreq.py's JSON) and the vault. Prints the journal digest sha256(journal), the value the
vault hands its verifier with the seal; exit 1 on any difference."""
import hashlib, json, sys

j = bytes.fromhex(open(sys.argv[1]).read().strip().removeprefix("0x"))
r = json.load(open(sys.argv[2]))
vault = sys.argv[3].lower()
if len(j) != 11 * 32:
    sys.exit(f"the journal is {len(j)} bytes, not 352")
w = [j[32 * i: 32 * (i + 1)] for i in range(11)]
u = lambda b: int.from_bytes(b, "big")
a = lambda b: "0x" + b[12:].hex()
checks = [("chain id", u(w[1]), 11155111), ("vault", a(w[2]), vault), ("burnRoot", "0x" + w[4].hex(), r["burnRoot"]),
          ("NOut", "0x" + w[5].hex(), r["nullifier"]), ("token", a(w[6]), r["token"].lower()),
          ("recipient", a(w[8]), r["recipient"].lower()), ("relayer", a(w[9]), r["relayer"].lower()),
          ("relayFee", u(w[10]), int(r["relayFee"]))]
bad = [f"{n}: journal {x}, request {y}" for n, x, y in checks if x != y]
if bad:
    sys.exit("the journal differs from the request: " + "; ".join(bad))
print("0x" + hashlib.sha256(j).hexdigest())
print(f"amount {u(w[7])} wei", file=sys.stderr)
