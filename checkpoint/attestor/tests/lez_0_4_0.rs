//! ferrata_attestor over a real LEZ v0.4.0 zone: the node answers of `e2e/runs/zone-v040-four-keys-1/answers` (four
//! sequencer keys, upstream's devnet at LEZ v0.4.0 `a255b42c` on a Logos Blockchain 0.4.0-rc.2 node, LEZ blocks
//! 1..=107 inscribed, the node's last irreversible block at the channel's tip).
//!
//! - The build with the cargo feature `lez-0-4-0` reads v0.4.0's blocks: it encodes the channel's opening transaction
//!   (`ChannelConfigOp`, inscription, fee transfer) so that it reproduces the node's hash, follows the zone's final tier
//!   to its tip, signs it, and the attestations of `t` keys make an input that rule (B) over v0.4.0 blocks accepts
//!   natively (`run_b`); fewer are refused. It signs nothing its LEZ node does not hold final, and nothing in the
//!   release candidates' layout.
//! - The default build passes over every v0.4.0 block (round 1's run: "did not sign one tip at or above T1").
//!
//! The zone's own channel keys are upstream's devnet keys; as in `attestor.rs`, the tests that sign re-key the channel
//! to a stand-in set K = {the key that inscribed the tip, k1, k2} (nMin 3, tMin 2) and sign with k1 and k2. The LEZ node
//! is stood in by every inscribed block served as final ([`devnet_lez_standin`]), then changed per test.
mod support;

use std::collections::BTreeMap;

use ferrata_attestor::{devnet_lez_standin, final_tier, NodeAnswers, LEZ_LAYOUT};
use serde_json::Value;
use support::*;

/// The recorded answers of the v0.4.0 zone's node.
fn zone() -> NodeAnswers {
    NodeAnswers::load(&dir().join("../../e2e/runs/zone-v040-four-keys-1/answers")).unwrap()
}

/// The zone's LEZ node, stood in: every block inscribed on the channel that this build parses, served as final.
fn honest_lez(a: &NodeAnswers) -> BTreeMap<u64, Option<Vec<u8>>> {
    devnet_lez_standin(a, &channel()).unwrap()
}

/// The transaction that opens the zone's channel (its ops: `ChannelConfigOp`, the inscription of block 1, the fee
/// transfer) and the node block that holds it.
fn opening_tx(a: &NodeAnswers) -> (Value, String, u64) {
    for b in &a.blocks {
        for tx in b["transactions"].as_array().unwrap() {
            let ops: Vec<u64> =
                tx["mantle_tx"]["ops"].as_array().unwrap().iter().map(|o| o["opcode"].as_u64().unwrap()).collect();
            if ops.first() == Some(&0x10) {
                assert_eq!(ops, [0x10, 0x11, 0x00], "the opening transaction's ops");
                return (
                    tx.clone(),
                    b["header"]["id"].as_str().unwrap().to_string(),
                    b["header"]["slot"].as_u64().unwrap(),
                );
            }
        }
    }
    panic!("no transaction with a ChannelConfigOp in the zone's answers");
}

#[cfg(feature = "lez-0-4-0")]
mod v040 {
    use attestor_core::{sign_certificate, Deployment};
    use checkpoint_core::input::CheckpointInputB;
    use checkpoint_core::Hash;
    use ferrata_attestor::{
        assemble_unchecked, base_from_answers, bedrock_tier, collect, decode_input, decode_input_or_bare, deployment_of,
        fixture_meta, rekey_base, retip, rotate_base, run_b, Attestor, FinalTier, Inscription,
    };
    use serde_json::json;

    use super::*;

    /// The key that inscribed the zone's last block (107): upstream's devnet sequencer 0.
    const TIP_SIGNER: &str = "4d5a2a28cd75c1f2a9e96e9a2558c9fbd18041dee124325d8cab3042101c8479";
    const PROVER: [u8; 20] = [0x42; 20];

    fn k3() -> Vec<Hash> {
        vec![h(TIP_SIGNER), pk(&key("channel-1")), pk(&key("channel-2"))]
    }

    /// The zone's answers with the channel accrediting K = {the tip's signer, k1, k2}.
    fn zone_k3() -> NodeAnswers {
        let mut a = zone();
        a.channel["accredited_keys"] = json!(k3().iter().map(hex::encode).collect::<Vec<_>>());
        a
    }

    fn attestor(i: u32, d: &Deployment) -> Attestor {
        let ch = key(&format!("channel-{i}"));
        let att = key(&format!("attestation-{i}"));
        Attestor {
            deployment: *d,
            channel_key: pk(&ch),
            certificate: sign_certificate(&ch, d, &pk(&att)),
            att_key: att,
        }
    }

    /// The input over the zone's final blocks 90..=107 (T = 107) built from the node's answers, with K, nMin 3, tMin 2;
    /// `bedrockGenesisId` is the zone's fork digest, as on a Logos Blockchain 0.4.0-rc.2 zone.
    fn base() -> Vec<u8> {
        let a = zone_k3();
        let digest =
            bedrock_tier(&a, &channel()).unwrap().fork_digest.expect("a 0.4.0-rc.2 node serves the fork digest");
        let rule = base_from_answers(&a, &channel(), digest, 90, 107, 3, 2).unwrap();
        checkpoint_core::lez_0_4_0::prover::append(&rule, &PROVER).unwrap()
    }

    fn read(a: &NodeAnswers, lez: &BTreeMap<u64, Option<Vec<u8>>>) -> anyhow::Result<FinalTier> {
        final_tier(a, &mut lez.clone(), &channel(), None)
    }

    #[test]
    fn the_build_reads_lez_v040_blocks() {
        assert_eq!(LEZ_LAYOUT, "v0.4.0");
        let a = zone();
        // Every inscribed block parses: the stand-in serves blocks 1..=107.
        let lez = honest_lez(&a);
        assert_eq!(lez.keys().copied().collect::<Vec<_>>(), (1..=107).collect::<Vec<_>>());
    }

    #[test]
    fn the_channels_opening_transaction_reproduces_the_nodes_hash() {
        let a = zone();
        let (tx, node_block, slot) = opening_tx(&a);
        let ins = Inscription::from_node(&tx, 1, &node_block, slot).unwrap();
        assert!(ins.fork_digest.is_some());
        let payload = ins.payload().unwrap();
        assert_eq!(u64::from_le_bytes(payload[..8].try_into().unwrap()), 1, "it inscribes block 1");
        let c = ins.check(&channel()).unwrap();
        assert_eq!((c.tx_hash, c.signer), (ins.tx_hash, h(TIP_SIGNER)));
        // Each field of the ChannelConfigOp is in the encoding: one changed and no byte order reproduces the hash.
        for (field, value) in [
            ("posting_timeframe", json!(61)),
            ("posting_timeout", json!(26)),
            ("configuration_threshold", json!(2)),
            ("transfer_threshold", json!(2)),
            ("parent", json!("01".repeat(32))),
            ("channel", json!("02".repeat(32))),
        ] {
            let mut t = tx.clone();
            t["mantle_tx"]["ops"][0]["payload"][field] = value;
            let e =
                Inscription::from_node(&t, 1, &node_block, slot).err().unwrap_or_else(|| panic!("{field}: accepted"));
            assert!(e.to_string().contains("no encoding reproduces its hash"), "{field}: {e}");
        }
        let mut t = tx.clone();
        t["mantle_tx"]["ops"][0]["payload"]["keys"].as_array_mut().unwrap().swap(0, 1);
        assert!(Inscription::from_node(&t, 1, &node_block, slot).is_err(), "the keys' order is in the encoding");
        t["mantle_tx"]["ops"][0]["payload"]["keys"].as_array_mut().unwrap().pop();
        assert!(Inscription::from_node(&t, 1, &node_block, slot).is_err(), "the key count is in the encoding");
    }

    #[test]
    fn the_final_tier_of_the_zone_is_its_last_block_checked_against_the_lez_node() {
        let a = zone();
        let t = read(&a, &honest_lez(&a)).unwrap();
        assert!(t.lez_checked);
        assert_eq!((t.tip.tip_id, t.tip_signer, t.keys.len(), t.posting_timeframe), (107, h(TIP_SIGNER), 4, 60));
        assert_eq!(t.tip.tip_hash, carried_hash(&honest_lez(&a)[&107].clone().unwrap()));
        assert!(t.fork_digest.is_some());
        // The Bedrock node's view alone agrees on the tip (it starts at block 2: block 1's transaction opens with the
        // ChannelConfigOp, and the devnet helper takes only transactions whose first op is the inscription).
        let b = bedrock_tier(&a, &channel()).unwrap();
        assert_eq!((b.tip, b.first_block), (t.tip, 2));
    }

    #[test]
    fn t_attestations_of_the_zones_tip_are_accepted_by_rule_b_over_v040_blocks() {
        let base = base();
        let d = deployment_of(&decode_input(&base).unwrap().0.config);
        let a = zone_k3();
        let tier = read(&a, &honest_lez(&a)).unwrap();
        assert_eq!(tier.tip.tip_id, 107);
        let atts: Vec<_> = (1..=2).map(|i| attestor(i, &d).attest(&tier, None).unwrap()).collect();
        let c = collect(&base, &atts).unwrap();
        assert_eq!((c.n, c.t, c.kept.len()), (3, 2, 2));
        let (input, restored) = decode_input(&c.input).unwrap();
        assert_eq!(restored, PROVER, "collect restores the post-F-1 input's prover");
        let outcome = run_b(&input).expect("rule (B) over v0.4.0 blocks accepts t attestations");
        assert_eq!((outcome.threshold, outcome.attestors), (2, 2));
        assert_eq!(outcome.journal.n, 3);
        let assembled = assemble_unchecked(&base, &atts).unwrap();
        assert!(CheckpointInputB::decode(&assembled).is_err(), "the complete input is not a bare 17-word rule input");
        let (assembled_rule, assembled_prover) = decode_input(&assembled).unwrap();
        assert_eq!(assembled_prover, PROVER, "assemble restores the same prover");
        assert_eq!(assembled_rule.attestations, atts);
        let meta = fixture_meta("v040-collected", &assembled, "18-word round trip", None).unwrap();
        let journal = hex::decode(meta["journal"].as_str().unwrap()).unwrap();
        assert_eq!(journal.len(), 18 * 32);
        assert_eq!(checkpoint_core::lez_0_4_0::prover::prover_of(&journal).unwrap(), PROVER);
        assert_eq!(meta["prover"].as_str(), Some(format!("0x{}", hex::encode(PROVER)).as_str()));
        assert_eq!(&journal[..544], outcome.journal.encode());

        // t - 1: the collector refuses, and the rule refuses the same input assembled without the check.
        let e = collect(&base, &atts[..1]).unwrap_err();
        assert!(e.to_string().contains("too few attestations"), "{e}");
        let one = assemble_unchecked(&base, &atts[..1]).unwrap();
        let refused = run_b(&decode_input(&one).unwrap().0).unwrap_err();
        assert_eq!(refused, "Core(InsufficientAttestations { have: 1, need: 2 })");
    }

    #[test]
    fn a_bare_rule_input_or_a_zero_prover_is_refused_on_the_v040_path() {
        let base = base();
        let (rule, prover) = decode_input(&base).unwrap();
        assert_eq!(prover, PROVER);
        let bare = rule.encode();
        let zero = checkpoint_core::lez_0_4_0::prover::append(&bare, &[0; 20]).unwrap_err();
        assert_eq!(zero, checkpoint_core::lez_0_4_0::prover::ProverError::Zero);
        let mut with_zero = bare.clone();
        with_zero.extend([0; 20]);
        for bad in [bare, with_zero] {
            assert!(collect(&bad, &[]).is_err(), "collect accepted an input without a usable prover");
            assert!(assemble_unchecked(&bad, &[]).is_err(), "assemble accepted an input without a usable prover");
            assert!(fixture_meta("bad-v040", &bad, "bad prover", Some("anything")).is_err());
        }
    }

    #[test]
    fn the_set_up_steps_keep_the_post_f1_prover_and_still_take_a_bare_rule_input() {
        // retip, rekey, rotate and deployment run on a bare rule input before realblocks-crown appends the prover (the
        // zone scripts' order), and on the complete input after: each keeps the form it was given (review k51 M-2).
        let bound = base();
        let (rule, _) = decode_input(&bound).unwrap();
        let bare = rule.encode();
        assert_eq!(decode_input_or_bare(&bare).unwrap().1, None);
        assert_eq!(decode_input_or_bare(&bound).unwrap().1, Some(PROVER));
        let corrupt = &bare[..bare.len() / 2];
        let e = decode_input_or_bare(corrupt).err().expect("half a rule input does not decode").to_string();
        assert!(e.contains("neither a bare rule input ("), "both decodings' errors named: {e}");
        assert_eq!(deployment_of(&decode_input_or_bare(&bound).unwrap().0.config), deployment_of(&rule.config));
        let a = zone_k3();
        let steps: [(&str, Box<dyn Fn(&[u8]) -> Vec<u8>>); 3] = [
            ("retip", Box::new(|b: &[u8]| retip(b, &a, 107).unwrap())),
            ("rekey", Box::new(|b: &[u8]| rekey_base(b, &k3(), 3, 2).unwrap())),
            ("rotate", Box::new(|b: &[u8]| rotate_base(b, &[1, 2, 3], &[]).unwrap())),
        ];
        for (step, f) in &steps {
            let out = f(&bound);
            assert_eq!(&out[out.len() - 20..], &PROVER, "{step}: the prover is not the input's last 20 bytes");
            assert_eq!(decode_input(&out).unwrap().1, PROVER, "{step}");
            let out_bare = f(&bare);
            assert!(CheckpointInputB::decode(&out_bare).is_ok(), "{step}: a bare input did not stay bare");
            assert_eq!(&out[..out.len() - 20], out_bare.as_slice(), "{step}: the rule input differs between the forms");
        }
    }

    #[test]
    fn a_deployment_pinned_to_another_fork_digest_is_refused_by_the_v040_build() {
        // The zone's blocks under a configuration whose bedrockGenesisId is not the zone's fork digest, attested by t
        // keys for that deployment: the zone's transactions carry another digest, the rule's own refusal (as
        // checkpoint_b_lez040 prints it; checkpoint-core's tests/lez_0_4_0.rs makes the same input by hand).
        let a = zone_k3();
        let other_rule = base_from_answers(&a, &channel(), [0xd2; 32], 90, 107, 3, 2).unwrap();
        let other = checkpoint_core::lez_0_4_0::prover::append(&other_rule, &PROVER).unwrap();
        let d = deployment_of(&decode_input(&other).unwrap().0.config);
        let tier = read(&a, &honest_lez(&a)).unwrap();
        let atts: Vec<_> = (1..=2).map(|i| attestor(i, &d).attest(&tier, None).unwrap()).collect();
        let input = assemble_unchecked(&other, &atts).unwrap();
        assert_eq!(run_b(&decode_input(&input).unwrap().0).unwrap_err(), "WrongForkDigest");
        // the same attestors' input over the zone's own digest is accepted (the test above, with this deployment's keys)
        let d = deployment_of(&decode_input(&base()).unwrap().0.config);
        let atts: Vec<_> = (1..=2).map(|i| attestor(i, &d).attest(&tier, None).unwrap()).collect();
        assert!(run_b(&decode_input(&assemble_unchecked(&base(), &atts).unwrap()).unwrap().0).is_ok());
    }

    #[test]
    fn nothing_the_lez_node_does_not_hold_final_is_signed() {
        let a = zone();
        let honest = honest_lez(&a);
        // Block 107 still pending in the LEZ node: the tip is 106.
        let mut lez = honest.clone();
        lez.insert(107, Some(with_status(&honest[&107].clone().unwrap(), 0)));
        assert_eq!(read(&a, &lez).unwrap().tip.tip_id, 106);
        // The LEZ node holds another block 107 (one body byte changed): never signed; the tip is 106.
        let mut other = honest[&107].clone().unwrap();
        let at = other.len() - 2;
        other[at] ^= 1;
        lez.insert(107, Some(other));
        assert_eq!(read(&a, &lez).unwrap().tip.tip_id, 106);
        // A LEZ node that holds none of the inscribed blocks final: refused.
        let none: BTreeMap<u64, Option<Vec<u8>>> = honest.keys().map(|&id| (id, None)).collect();
        let e = read(&a, &none).unwrap_err();
        assert!(e.to_string().contains("holds none of the blocks"), "{e}");
    }

    #[test]
    fn the_release_candidates_blocks_are_passed_over_by_the_v040_build() {
        let lab = lab_answers();
        assert!(honest_lez(&lab).is_empty(), "no lab block parses as v0.4.0's");
        let e = read(&lab, &BTreeMap::new()).unwrap_err();
        assert!(e.to_string().contains("no LEZ block among the node's final inscriptions"), "{e}");
    }
}

/// The default build (the release candidates' layout) over the v0.4.0 zone: no block parses, so nothing is signed.
#[cfg(not(feature = "lez-0-4-0"))]
#[test]
fn the_default_build_passes_over_every_v040_block() {
    assert_eq!(LEZ_LAYOUT, "v0.4.0-rc1");
    let a = zone();
    assert!(honest_lez(&a).is_empty());
    let e = final_tier(&a, &mut BTreeMap::new(), &channel(), None).unwrap_err();
    assert!(e.to_string().contains("no LEZ block among the node's final inscriptions"), "{e}");
    // The opening transaction still encodes (opcode 0x10 is in both builds).
    let (tx, node_block, slot) = opening_tx(&a);
    ferrata_attestor::Inscription::from_node(&tx, 1, &node_block, slot).unwrap();
}
