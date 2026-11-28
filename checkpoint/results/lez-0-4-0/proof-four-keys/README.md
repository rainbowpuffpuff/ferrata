# A real `checkpoint_b_lez040` proof over a LEZ v0.4.0 zone's real blocks

The rule (B) input of `vault/test/real/inputs/zone-v040-four-keys-1/` (written and held byte for byte by checkpoint-core's
test `the_v040_vault_fixture_is_this_rule_b_checkpoint`): the real LEZ v0.4.0 blocks 1..=26 of the four-key zone
`e2e/runs/zone-v040-four-keys-1` (four LEZ v0.4.0 sequencers on a Logos Blockchain 0.4.0-rc.2 node) and the real
inscription of T = block 24 by its producer; three **stand-in** attestors, whose attestation keys stand-in channel keys
certify (the zone's own channel keys could not certify attestation keys after the run), so the key set is the real
producer and three stand-ins, n = 4, t = 3, the deployment's floors nMin 3, tMin 2. No burn: the zone ran no bridge
program. Proven on 28 November 2026 on the build box (32 threads), RISC Zero 3.1.0, not dev mode
([`steps.txt`](steps.txt)):

| Step | Result |
|---|---|
| r0vm executor, `checkpoint_b_lez040` (`0x04a6ba29…6e7f`, [`../README.md`](../README.md)) | 6,298,420 user cycles, 7 segments of 2^20, journal equal to the native one ([`exec.log`](exec.log)) |
| The release candidates' rule (B) programs on the same input | refused in the guest: `checkpoint_b_0_3_5` `Core(BadLength …)`, `checkpoint_b` `BadLength …` ([`exec-checkpoint_b_0_3_5.log`](exec-checkpoint_b_0_3_5.log), [`exec-checkpoint_b.log`](exec-checkpoint_b.log)) |
| `ferrata-e2e prove` (r0vm 3.1.0, CPU) | 596.0 s, succinct receipt 224,314 B, verified against the image id, journal equal to the native one ([`prove.json`](prove.json)) |
| `identity_p254` | 29.0 s ([`p254.json`](p254.json)) |
| Groth16 (RISC Zero's prover image `v2026-10-20.1`, a Modal function, `e2e/crown/wrap.py`) | 16 s; seal 260 B, selector `0xe71e6620` (verifier 3.1.0), the Groth16 receipt verified, journal sha256 `09b2e80a…5079` ([`groth16.json`](groth16.json), [`seal.hex`](seal.hex), [`journal.hex`](journal.hex)) |
| The Groth16 receipt under `checkpoint_b_0_3_5`'s id | does not verify ([`steps.txt`](steps.txt)) |

The vault fixture made from it: `vault/test/real/fixtures/zone-v040-four-keys.json`; the suite: `cd vault && forge test
--match-path test/real/ZoneV040.t.sol` (10 of 10 on the build box, RISC Zero's real Groth16 verifier 3.1.0 and its
emergency stop: `vault/results/lez-0-4-0/zone040.log`).
