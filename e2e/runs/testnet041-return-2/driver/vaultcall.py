"""vaultcall.py JOURNAL_HEX_FILE: prints the Checkpoint tuple and the prover of an 18-word checkpoint journal
(post-F-1), in cast's tuple syntax: '(nMin,tMin,parentState,newState,burnRoot,burnCount,importedLeafCount,sunset,
echoNonce,tipId,tipHash,n,t)' and the prover address, one per line. Word 0 is the domain, 1 the chain id, 2 the vault,
3 the LEZ configuration id; the vault re-derives those itself."""
import sys
j = bytes.fromhex(open(sys.argv[1]).read().strip().removeprefix("0x"))
assert len(j) == 18 * 32, len(j)
w = [j[i * 32:(i + 1) * 32] for i in range(18)]
u = lambda b: int.from_bytes(b, "big")
x = lambda b: "0x" + b.hex()
assert u(w[1]) == 11155111, u(w[1])
fields = [u(w[4]), u(w[5]), x(w[6]), x(w[7]), x(w[8]), u(w[9]), u(w[10]), "true" if u(w[11]) else "false", x(w[12]),
          u(w[13]), x(w[14]), u(w[15]), u(w[16])]
print("(" + ",".join(str(f) for f in fields) + ")")
print("0x" + w[17][12:].hex())
print("vault 0x" + w[2][12:].hex(), "configId", x(w[3]), file=sys.stderr)
