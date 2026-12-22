"""seal_check.py SEAL_FILE IMAGE_ID JOURNAL_HEX|@FILE.json: a Groth16 seal against RISC Zero's own verifiers on Sepolia, by
eth_call only (nothing is sent). For a 3.2.0 seal: the 3.2.0 verifier, its stop and the router accept it, the 3.1.0 verifier
refuses it, and every one refuses the seal with one byte changed."""
import hashlib, json, subprocess, sys, tomllib, urllib.request
D = "/home/q/ferrata-testnet041/tmp/risc0-320/deployment.toml"
RPC = "https://ethereum-sepolia-rpc.publicnode.com"
seal, image, journal = open(sys.argv[1]).read().strip(), sys.argv[2], sys.argv[3]
if journal.startswith("@"):
    journal = json.load(open(journal[1:]))["journal"]
seal = seal if seal.startswith("0x") else "0x" + seal
c = tomllib.load(open(D, "rb"))["chains"]["ethereum-sepolia"]
v = {x["version"]: x for x in c["verifiers"] if x["name"] == "RiscZeroGroth16Verifier"}
dig = "0x" + hashlib.sha256(bytes.fromhex(journal.removeprefix("0x"))).hexdigest()


def call(to, s):
    data = subprocess.run(["cast", "calldata", "verify(bytes,bytes32,bytes32)", s, image, dig], capture_output=True, text=True,
                          check=True).stdout.strip()
    body = {"jsonrpc": "2.0", "id": 1, "method": "eth_call", "params": [{"to": to, "data": data}, "latest"]}
    r = urllib.request.Request(RPC, json.dumps(body).encode(), {"content-type": "application/json", "user-agent": "curl/8"})
    a = json.load(urllib.request.urlopen(r, timeout=30))
    return "accepted" if "result" in a else "refused " + str(a["error"].get("data") or a["error"].get("message"))[:10]


bad = seal[:-4] + ("00" if seal[-4:-2] != "00" else "01") + seal[-2:]
print("selector", seal[:10], "| seal bytes", len(seal) // 2 - 1, "| journal digest", dig)
for name, to in (("3.2.0 verifier", v["3.2.0"]["verifier"]), ("3.2.0 stop", v["3.2.0"]["estop"]), ("router", c["router"]),
                 ("3.1.0 verifier", v["3.1.0"]["verifier"])):
    print(f"{name:15s} {to}  seal: {call(to, seal):19s} one byte changed: {call(to, bad)}")
