# ADR 0068: Rule (A) on LEZ's public testnet takes the zone's 4 founding channel keys with t = 3, and a wait of 39,660 s

- **Date:** 18 December 2026; corrected 22 December 2026 (the vault can follow a change of the channel's keys)
- **Status:** accepted; the vault deployed on Sepolia with both (EVIDENCE row 335), and the return leg run under them (row 336)
- **Requirements:** RFP-022 Sec.2, Sec.3, S.1

## Context

Ferrata's vault for LEZ's public testnet (LEZ v0.4.1) takes checkpoints under rule (A). A tip counts once t keys of
the channel's committee, other than the tip's producer, have inscribed LEZ blocks after it. A checkpoint is finalised
only after a wait W that starts when its candidate is submitted. The vault takes the committee it starts from out of its
genesis state and the floor of the wait from deltaFloor. Both had to be chosen before the vault was deployed on 18
December 2026. The channel was created with 4 keys and threshold 3. Its live configuration has 5 keys and threshold 4,
and the fifth key had not posted since 17 December. Under the live set, rule (A) refused every tip. Bedrock marked the
newest Finalized LEZ block 1,004 L1 blocks (7 h 50 min) below the L1 head when this was measured. The design default
for the wait was 3 h 01 min.

## Options considered

1. The live configuration: 5 keys, t = 4. *Recorded:* deploy/testnet041/RUN-ORDER.md:63-68 (one consistent key set,
   the creation configuration or the live one, never the 4 keys with the live tip; under the live set rule (A) refused
   every tip).
2. The creation configuration with the design default wait of 3 h 01 min. *Recorded:* deploy/testnet041/RUN-ORDER.md:68
   (deltaFloor is not an input of the parameters: the default 3 h 01 min, or 39660 s if the owner takes the derived
   value). That wait is shorter than the 7 h 50 min by which Bedrock's finality lagged the head.
3. The creation configuration (its 4 keys in order, t = 3, its configTipHash) with a derived wait of 39,660 s.

## Decision

The third. The vault's genesis state holds the channel's creation configuration: the keys `09f5c8bf…`, `491422db…`,
`6704e6c2…` and `84691d3d…` in that order, t = 3, configTipHash `6f10f3ff…f235d`. Its deltaFloor is 39,660 s =
Delta_g + S + epsilon = 10 h + 1 h + 1 min. Delta_g covers Bedrock's finality: in 10 h the L1 makes 1,281 blocks on
average, 7.9 standard deviations above 1,000, and the measured lag was 1,004 blocks. S is 1 h for the watchers to see a
candidate and cancel it. Epsilon is 1 min of clock skew. With t = 3 and turnSeconds 900, the wait is W = deltaFloor +
(t − 1) × 900 s = 41,460 s (11 h 31 min). The checkpoint builder refuses a span that contains a configuration change,
and the driver watched for one during the wait.

## Rationale and trade-offs

The creation set is the set that signs. The run's tip was inscribed by one of its four keys and supported by the other
three (row 336). The live set's fifth key, `431e4ff1…`, inscribed nothing from LEZ block 21,826 on, so under the live
set nothing could ever be released. None of the four keys is ours. The cost: our checkpoint builder does not put a
change of the channel's keys into a checkpoint yet, and refuses a span that contains one. With 4 keys and t = 3, every
key but the producer must sign. That is below the proposal's six keys for production; it is a testnet with four
founding operators. The derived wait makes the return leg slow: the candidate was submitted at 14:29Z on 19 December,
the beacon recorded at 02:00Z on 20 December, and the finalisation accepted at 03:46Z (row 336). The design default
would have left the wait shorter than Bedrock's finality lag.

## Correction, 22 December 2026

This record said that the vault cannot follow a change of the channel's keys, because its lezConfigId is immutable, and
that a new vault would be needed. That was wrong. The lezConfigId names the channel, the bridge program and the vault,
and no keys. The keys are in the state each checkpoint continues: the genesis state first, then the last final
checkpoint's. The checkpoint program applies the channel's own changes to them, each signed by at least t(n) of the keys
before it (docs/design/bridge.md, "Key-set changes").

The channel has changed its keys four times since it was created: to 5, 6 and 5 keys on 10, 11 and 12 December, and to 6
on 22 December. The program follows them. Starting from this vault's four keys and given the first three transactions, it
accepts a real tip of the public testnet, block 15706, supported by four of the then five keys, with a real proof. Given
the fourth as well, its state holds the six keys of 22 December (checkpoint/attestor/tests/key_changes.rs, EVIDENCE row
352).

The decision stands for another reason: only the four founding keys inscribe blocks, and with five or six keys rule (A)
needs four of them besides the producer.

## Sources

- deploy/testnet041/RUN-ORDER.md:63-68 (the key set the run took; the live set's fifth key; the default wait)
- checkpoint/attestor/tests/data/rule-a-standin/params.json:29-39 (the derivation of deltaFloor and of W)
- e2e/runs/testnet041-return-1/README.md:18-21 (the committee, the creation configuration and the live one; the
  proposal's six keys for production)
- e2e/runs/testnet041-bridge-1/README.md:9 (the vault: mode A, deltaFloor 39660 s)
- checkpoint/crates/checkpoint-core/src/state.rs:9-42, 53-66 (what the lezConfigId and the state hold);
  checkpoint/crates/checkpoint-core/src/lez_0_4_0/rule.rs:141-186 (a key change applied)
- EVIDENCE rows 335, 336, 352
