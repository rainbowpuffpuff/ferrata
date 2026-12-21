# freezes (wave 5): shared settings. Sourced by the scripts in bin/. No key material here: K names the keystore
# directory the return-leg driver uses (out/returnrun/run/public.conf); files there are passed to cast by path only.
W=${W:?W: the workspace}; O="$W/out/freezes"; RAW="$O/raw"; RUN="$O/run"
export TMPDIR="$W/tmp/freezes"
C=$FW/home/.foundry/bin/cast
RPC=https://ethereum-sepolia-rpc.publicnode.com
RPC2=https://rpc.sepolia.ethpandaops.io
VA=0x1f4ee38Caec1e59427137EE36d47540Cb8BE7112; VAULT_BLOCK=12365517
FA=0x8751ca0f8CF3168E3e2D56Af3F16a412a4A8Ed23          # the vault's freeze authority
W1=0x5BA35bC5438b99d2556d9b2e9cFb6E8A4Cb7a916; W2=0xD43A5241E754C7D792418895f732e436a929Fc90   # watchers
DEP=0xF09425813074E8B3d8c8C293eA0C7Bdd94C7317f          # run022's depositor (only as an eth_call sender)
REL=0x727d18759b2F120e228275D00a9690450E896cfD          # run022's relayer (only as an eth_call sender)
TUSD=0xd2aa6232A1c5FF2eF7543785F0f363257e11e02F; ETH=0x0000000000000000000000000000000000000000
K=$W/keys/sepolia
ABI=$V/wt-testnet041-rulea/vault/out
LEZ_RPC=https://testnet.lez.logos.co
now() { date -u +%FT%TZ; }
