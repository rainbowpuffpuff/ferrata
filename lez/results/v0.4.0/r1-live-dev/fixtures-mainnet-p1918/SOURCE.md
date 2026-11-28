# Mainnet light-client data, sync-committee periods 1918 to 1922 (Fulu)

Fetched on 28 Nov 2026 (about 17:23Z) from a public beacon node's standard light-client API, as SSZ
(`Accept: application/octet-stream`), the way `crates/ferrata-spectests/fixtures/mainnet-p1899/` was (its
SOURCE.md), for a live run whose instance must start inside the finalized header's weak-subjectivity period (the
program bounds `Init` and every update by it; the 6 November set's period has passed):

- `bootstrap.ssz`: `GET https://lodestar-mainnet.chainsafe.io/eth/v1/beacon/light_client/bootstrap/0x66ba09b9b289f6b22f626cf27cbd12ad110b05af6e80ab6f333aba62c7675bab`
  (`Eth-Consensus-Version: fulu`): the block at slot 15,712,256, the first slot of period 1918, whose root a second
  provider (`ethereum-beacon-api.publicnode.com`, `GET /eth/v1/beacon/headers/15712256`) reports as that one.
- `update_0.ssz` … `update_4.ssz`: `GET …/eth/v1/beacon/light_client/updates?start_period=1918&count=5`, each chunk
  `u64 length ‖ fork digest ‖ SSZ`; all five carry digest `0x8c9f62fe` (mainnet Fulu, as the 1899 set's), stripped here.

Independent check: the bootstrap's header root is the checkpoint root above, and the finalized block roots of the five
updates (each update's `finalized_header`, hashed here) equal the canonical roots the second provider reports for those
slots (`GET /eth/v1/beacon/headers/{slot}`); `expected.json` holds them, and the live driver holds the run's instance to
them after each update (`--fixtures DIR`):

| slot | canonical root |
|---|---|
| 15,712,256 | 0x66ba09b9b289f6b22f626cf27cbd12ad110b05af6e80ab6f333aba62c7675bab |
| 15,720,512 | 0xcca62001c6cc82c2c65e7ab501838afe873073b5987197587b7087805944e322 |
| 15,728,640 | 0x8ce91adf926506f33b740771dcff3e0064015ab71dfddb19e1681477663978f0 |
| 15,736,832 | 0xf1fe5e1ed26783f87fe6edfbfe30e6c6d9501494d8444521eea24fbd4c5ab322 |
| 15,745,024 | 0xace1a55ff4c1baa09ccd0bac49910abbdecb8e66fe706be25dc79c934df2fdbd |

The updates' signatures and committee hand-overs are verified by the program itself when the run applies them.
`SHA256SUMS` pins the files (the driver checks them against it).
