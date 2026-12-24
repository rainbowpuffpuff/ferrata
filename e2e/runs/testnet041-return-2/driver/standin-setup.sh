#!/usr/bin/env bash
# standin-setup.sh PORT: the stand-in for return2's rehearsal, on MY anvil fork of Sepolia at 127.0.0.1:PORT.
#  1. 20 synthetic burns (bin/standin-burns.py): 2 "old" ones in stand-in block 2, 18 new ones in block 5 (9 ETH, 9 of
#     the stand-in vault's test token; r09 and r18 in denomination 1), each to its own recipient;
#  2. the stand-in zone of the candidate (`ferrata_rule_a standin`, blocks 1..8: T = 5, support 6, 7, 8);
#  3. the parent: the stand-in state at T0 = 1 carried over blocks 2..3 (`ferrata_rule_a parent --parent-tip 3`): 2 burns,
#     the shape of the public run's parent (the finalised checkpoint at 22448 with 2 burns). It is the stand-in vault's
#     genesisState, so the rehearsal's candidate chains from a parent that is not empty, as the public one does;
#  4. the stand-in vault (FerrataVaultV040, mode A, delta 39,660 s) deployed with that genesis (bin/deploy-anvil.sh;
#     deployer impersonated, the same address 0xbC86..38BA as rulea's stand-in).
# Writes $W/out/return2/rehearse/inputs/. Sends nothing outside 127.0.0.1.
set -euo pipefail
PORT=${1:?PORT}; W=$W; I=$W/out/return2/rehearse/inputs; T=$W/out/return2/tools/ferrata_rule_a
OLD=$W/out/returnrun/rehearse/inputs; mkdir -p "$I"
VA=0xbC869F1Ff1079543525eab00D47206faa63C38BA; TOKEN=${TOKEN:-0x61e5E992Af531d49DEC77426151e2A99E79E6cee}
REL=0x727d18759b2F120e228275D00a9690450E896cfD; BRIDGE=0x2de1cc058aaf9c5c4383463284fb0e53d07fd9246803c6406bcb910e44eef531
CID=$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["lezConfigId"])' $OLD/params-standin.json)
cp $OLD/template-15706.txt $I/
python3 -I $W/out/return2/bin/standin-burns.py "$I" "$CID" "$VA" "$TOKEN" "$REL"
rm -rf "$I/zone-candidate"
$T standin --template $I/template-15706.txt --template-id 15706 --bridge $BRIDGE --blocks 8 --burns $I/burns.json --burns-at 5 \
  --out "$I/zone-candidate" > "$I/zone-candidate.json"
python3 -I -c 'import json,sys; print("stand-in burns by block:", json.load(open(sys.argv[1]))["burns"]["blocks"])' "$I/zone-candidate.json"
$T parent --params $OLD/params-standin.json --lez "$I/zone-candidate/lez/blocks.txt" --node-view "$I/zone-candidate/node-view" \
  --t0 1 --parent-tip 3 > "$I/parent.json"
python3 -I - "$OLD/params-standin.json" "$I/parent.json" "$I/params-standin2.json" <<'PY'
import json, sys
p = json.load(open(sys.argv[1])); par = json.load(open(sys.argv[2]))
assert par["burnCount"] == 2 and par["tipId"] == 3, par
assert par["lezConfigId"] == p["lezConfigId"], (par["lezConfigId"], p["lezConfigId"])
p["genesisState"] = par["state"]
p["_source"] = p["_source"] + " | return2: genesisState = the stand-in state at T0 = 1 carried over blocks 2..3 (2 burns), bin/standin-setup.sh"
p["_return2"] = {"parent": par}
json.dump(p, open(sys.argv[3], "w"), indent=2)
print("stand-in genesisState (the parent with 2 burns):", par["state"])
PY
echo '{"what": "the stand-in vault on my anvil fork (return2)", "chainId": 11155111, "vault": "'$VA'", "configId": "'$CID'"}' > $I/identity.json
if [ "$($FW/home/.foundry/bin/cast code $VA --rpc-url http://127.0.0.1:$PORT)" = 0x ]; then
  DEPLOYER=0x5EA1A00000000000000000000000000000000001 EXPECT_VAULT=$VA bash $W/out/return2/bin/deploy-anvil.sh "$PORT" "$I/params-standin2.json" return2-standin
fi
python3 -I -c 'import json,sys; r=json.load(open(sys.argv[1])); print("deployed: vault", r["vault"], "token", r["token"])' $W/out/return2/rehearse/anvil/return2-standin/record.json
