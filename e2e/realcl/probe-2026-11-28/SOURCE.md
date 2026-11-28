# A local devnet's own consensus layer: a Gloas bootstrap, its period's update and two finality updates

Recorded on 28 November 2026 (15:05Z-15:07Z) from a local Ethereum network started with `e2e/realcl/devnet.sh`
(nothing public: no discovery, no peers, loopback only): reth v2.11.0, Lodestar v1.51.0 (beacon node and validator
client), 64 interop validators in prysmctl v7.3.2's genesis (`e2e/realcl/PINS`: each release asset's URL and sha256);
the mainnet preset with 3-second slots, every fork through Fulu at genesis and Gloas at epoch 1, the devnet's own fork
versions (`config.yaml`, the devnet's copy of `e2e/realcl/config.yaml`), chain id 11155111 (crown-driver pins Sepolia's).
With 64 validators the 512-member sync committee repeats each validator about eight times; every update here is
signed by all 512 members (`sync_aggregate` bits 512/512).

| file | what | from |
|---|---|---|
| `genesis.json`, `spec.json`, `version.json` | the node's genesis (validators root, time), its configuration, its version | `/eth/v1/beacon/genesis`, `/eth/v1/config/spec`, `/eth/v1/node/version` |
| `finality_checkpoints.json`, `beacon_header_64.json` | the finalized checkpoint (epoch 2, slot 64) | `/eth/v1/beacon/states/head/finality_checkpoints`, `/eth/v1/beacon/headers/<root>` |
| `bootstrap.ssz` | the checkpoint's light-client bootstrap (Gloas layout, 25,472 bytes) | `/eth/v1/beacon/light_client/bootstrap/<root>` |
| `update_0.ssz` | period 0's best update (its length and fork digest removed, as `scripts/fetch-sepolia-gloas.py` splits) | `/eth/v1/beacon/light_client/updates?start_period=0&count=1` |
| `finality_update_64.ssz`, `finality_update_96.ssz` | finality updates finalizing slots 64 and 96 (attested 128 and 160, signed at 129 and 161) | `/eth/v1/beacon/light_client/finality_update` |
| `validators.json` | the finalized state's 64 active validators (2,048 ETH: the weak-subjectivity period, 256 epochs) | `/eth/v1/beacon/states/finalized/validators?status=active` |
| `chain.json` | the instance's configuration as `e2e/realcl/lcbase.py` wrote it then (this directory is not a `crown-driver --chain devnet` fixture: its `update_0.ssz` is not a finality update, and its layout is earlier than the bootstrap's; lcbase.py now leaves such an update out) | built from `config.yaml` and `genesis.json` |
| `SOURCE.json` | every request, its answer's sha256 and the `Eth-Consensus-Version` it named | `e2e/realcl/lcbase.py` |

`SHA256SUMS` pins every file. These are this probe's own data; the round trip's are in `e2e/runs/zone-bridge-v040-realcl/`.
