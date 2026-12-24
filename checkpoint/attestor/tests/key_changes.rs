//! Rule (A) follows the key changes the public LEZ testnet has made. Its channel was created with four keys, the set
//! Ferrata's vault on Sepolia starts from (configuration `6f10f3ff…`), and has changed them four times since:
//!
//! | Bedrock slot | Change | Keys after it |
//! |---|---|---|
//! | 5389358 | `f86f219b…` added | 5 |
//! | 5420080 | `431e4ff1…` added | 6 |
//! | 5481837 | `f86f219b…` removed | 5 |
//! | 6398272 (22 December 2026) | `64314349…` added | 6 |
//!
//! `tests/data/testnet041-key-changes/` holds the four transactions as our Logos Blockchain node served them. The LEZ
//! blocks are the public ones of `tests/rule_a.rs`, 15702..=15713, from between the third and the fourth change. All of
//! it runs natively, by the code that `checkpoint_lez040` compiles. `e2e/runs/testnet041-key-changes/` has the proof of
//! one of these inputs.
#![cfg(feature = "lez-0-4-0")]

use std::fs;
use std::path::Path;

use checkpoint_core::input::CheckpointInput;
use checkpoint_core::lez_0_4_0::{prover, rule};
use checkpoint_core::rule::Outcome;
use checkpoint_core::state::State;
use checkpoint_core::Hash;
use ferrata_attestor::key_changes::{follow, key_change_of, KeyChange};
use ferrata_attestor::rule_a::{
    build, channel_inscriptions, config_from_params, load_blocks, load_node_events, parent_state, Ask,
};
use serde_json::Value;

/// The keys the channel was created with and the configuration that named them: the vault's genesis state.
const CREATION: [&str; 4] = [
    "09f5c8bf61074ea79f2d298c8e963c007c2c9b44ee1729f72cde59508a1f5f7e",
    "491422db53e9b3a2c3015915b3e334a7d0eaf8a9108872842daa3c4aa4e29506",
    "6704e6c2a87c9eb1fc2a5af9af9df2850564d780a47e89141358f487e51c2489",
    "84691d3d59b7b19347761d5da20eea151b26879734fa7155b683e95d07541245",
];
const CREATION_CONFIG: &str = "6f10f3ffc213e2d8f161142752e0bcabbe380b76b3904ee333f59c3cdf5f235d";
/// The third change's id: the configuration our node reported on 18 December (`rule-a-15706/node-view/channel.json`).
const CONFIG_18_DECEMBER: &str = "64941f56";
/// The fourth change's id: the configuration our node reported on 22 December.
const CONFIG_22_DECEMBER: &str = "fb5d16bd";
const CHANGES: [&str; 4] =
    ["5389358-e1eac192c40c75f8", "5420080-13bbf762b82ecee3", "5481837-e36a97ea802c42f8", "6398272-a3c816f55b8a008f"];
const T0: u64 = 15702;
const TIP: u64 = 15706;

fn data() -> std::path::PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/data")
}

fn json(p: impl AsRef<Path>) -> Value {
    serde_json::from_slice(&fs::read(p).unwrap()).unwrap()
}

fn hex32(s: &str) -> Hash {
    hex::decode(s.trim_start_matches("0x")).unwrap().try_into().unwrap()
}

/// The public vault's own configuration, as it was deployed (EVIDENCE row 335).
fn config() -> checkpoint_core::state::Config {
    let run = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../e2e/runs/testnet041-bridge-1");
    config_from_params(&json(run.join("params/params-A.json"))).unwrap()
}

fn changes() -> Vec<KeyChange> {
    let c = config();
    CHANGES
        .iter()
        .map(|f| {
            let tx = json(data().join(format!("testnet041-key-changes/{f}.json")));
            key_change_of(&tx, &c.channel_id, &c.bedrock_genesis_id).unwrap()
        })
        .collect()
}

/// Rule (A)'s input over 15702..=15713 with T = 15706, over the five keys the channel had on that day (the third
/// change's): the whole guest input, the prover's address last, and its meta.
fn span() -> (Vec<u8>, Value) {
    let (d, c, five) = (data().join("rule-a-15706"), config(), changes().remove(2));
    let blocks = load_blocks(&d.join("blocks.txt")).unwrap();
    let events = load_node_events(&d.join("l1")).unwrap();
    let (ins, seen) = channel_inscriptions(&events, &c.channel_id, &c.bedrock_genesis_id).unwrap();
    let parent = parent_state(T0, &blocks[&T0], five.keys, 900, five.id).unwrap();
    let ask = Ask {
        t0: T0,
        tip: TIP,
        echo_nonce: [0; 32],
        prover: [7; 20],
        allow_short: false,
        max_support: None,
        config_seen: Vec::new(),
    };
    build(&c, parent, &blocks, &ins, &seen, &ask).unwrap()
}

fn creation_keys() -> Vec<Hash> {
    CREATION.iter().map(|k| hex32(k)).collect()
}

/// The rule over that span when it starts from the creation keys and is given `changes`.
fn from_creation(changes: &[KeyChange]) -> Result<Outcome, String> {
    let bytes = span().0;
    let mut input = CheckpointInput::decode(prover::split(&bytes).unwrap().0).unwrap();
    (input.parent.keys, input.parent.config_tip_hash) = (creation_keys(), hex32(CREATION_CONFIG));
    input.config_changes = changes.iter().map(KeyChange::as_input).collect();
    rule::run_checkpoint(&input).map_err(|e| format!("{e:?}"))
}

fn short(keys: &[Hash]) -> Vec<String> {
    keys.iter().map(|k| hex::encode(&k[..4])).collect()
}

#[test]
fn each_change_names_the_one_before_it() {
    let c = changes();
    assert_eq!(hex::encode(c[0].parent), CREATION_CONFIG);
    for w in c.windows(2) {
        assert_eq!(w[1].parent, w[0].id, "a change names the configuration it replaces");
    }
    assert!(hex::encode(c[2].id).starts_with(CONFIG_18_DECEMBER));
    assert!(hex::encode(c[3].id).starts_with(CONFIG_22_DECEMBER));
    assert_eq!(c.iter().map(|x| x.keys.len()).collect::<Vec<_>>(), [5, 6, 5, 6]);
    assert_eq!(short(&c[3].keys), ["09f5c8bf", "431e4ff1", "491422db", "64314349", "6704e6c2", "84691d3d"]);
}

#[test]
fn from_the_vaults_keys_the_rule_follows_three_changes_to_a_checkpoint_of_five_keys() {
    let (c, (input, meta)) = (changes(), span());
    let (bytes, followed) = follow(&input, &meta, creation_keys(), hex32(CREATION_CONFIG), &c[..3]).unwrap();
    // The state it continues is another one, with four keys; the state it ends in is the same, with five.
    assert_eq!(followed["keys"].as_array().unwrap().len(), 4);
    assert_ne!(followed["parentState"], meta["parentState"]);
    assert_eq!(followed["newState"], meta["newState"]);
    assert_eq!(followed["keyChanges"].as_array().unwrap().len(), 3);
    let input = CheckpointInput::decode(prover::split(&bytes).unwrap().0).unwrap();
    let out = rule::run_checkpoint(&input).unwrap();
    assert_eq!((out.journal.n, out.threshold, out.support_keys), (5, 4, 4));
    assert_eq!((&out.new_state.keys, out.new_state.config_tip_hash), (&c[2].keys, c[2].id));
    assert_eq!(input.parent.digest(), hex32(followed["parentState"].as_str().unwrap()));
    // Given twice, or with a change missing, nothing is written.
    let e = follow(&bytes, &followed, creation_keys(), hex32(CREATION_CONFIG), &c[..3]).unwrap_err();
    assert!(format!("{e:#}").contains("already carries key changes"), "{e:#}");
    let e = follow(&span().0, &meta, creation_keys(), hex32(CREATION_CONFIG), &c[..2]).unwrap_err();
    assert!(format!("{e:#}").contains("another state"), "{e:#}");
}

#[test]
fn the_fourth_change_brings_the_state_to_the_six_keys_of_22_december() {
    // The change is later than these blocks; what is tested is that it chains and that the state then holds its keys.
    let c = changes();
    let out = from_creation(&c).unwrap();
    assert_eq!((out.journal.n, out.threshold), (6, 4));
    assert_eq!(out.new_state.keys, c[3].keys);
    assert!(hex::encode(out.new_state.config_tip_hash).starts_with(CONFIG_22_DECEMBER));
}

#[test]
fn without_the_changes_the_same_input_is_refused() {
    // One of its four supporting blocks was inscribed by `431e4ff1…`, a key only the second change accredits.
    let e = from_creation(&[]).unwrap_err();
    assert!(e.contains("NotAccredited"), "{e}");
}

#[test]
fn a_change_left_out_or_out_of_order_is_refused() {
    let c = changes();
    let skipped = [c[0].clone(), c[2].clone()];
    let swapped = [c[1].clone(), c[0].clone(), c[2].clone()];
    let repeated = [c[0].clone(), c[0].clone()];
    for bad in [&skipped[..], &swapped[..], &repeated[..]] {
        let e = from_creation(bad).unwrap_err();
        assert!(e.contains("ConfigParentMismatch"), "{e}");
    }
}

#[test]
fn a_change_with_too_few_signatures_or_one_that_does_not_verify_is_refused() {
    let c = changes();
    // The first change needs t(4) = 3 of the creation keys.
    let mut few = c[0].clone();
    few.signatures.truncate(2);
    let e = from_creation(&[few]).unwrap_err();
    assert!(e.contains("ConfigThresholdUnmet { have: 2, need: 3 }"), "{e}");
    // A signature given as another key's.
    let mut moved = c[0].clone();
    let taken: Vec<u16> = moved.signatures.iter().map(|(i, _)| *i).collect();
    moved.signatures[0].0 = (0..4).find(|i| !taken.contains(i)).unwrap();
    assert!(from_creation(&[moved]).is_err());
    // A key set changed after it was signed: the transaction's hash is another one.
    let mut forged = c[0].clone();
    let at = forged.tx.windows(32).position(|w| w == c[0].keys[4]).unwrap();
    forged.tx[at] ^= 1;
    assert!(from_creation(&[forged]).is_err());
}

#[test]
fn a_transaction_of_another_network_is_refused() {
    let c = config();
    let tx = json(data().join(format!("testnet041-key-changes/{}.json", CHANGES[0])));
    let mut other = c.bedrock_genesis_id;
    other[0] ^= 1;
    let e = key_change_of(&tx, &c.channel_id, &other).unwrap_err();
    assert!(format!("{e:#}").contains("no framing after the fork digest"), "{e:#}");
}

/// The vault holds this digest: it covers the keys and their configuration.
#[test]
fn the_vaults_state_digest_covers_the_keys() {
    let (c, bytes) = (changes(), span().0);
    let state: State = CheckpointInput::decode(prover::split(&bytes).unwrap().0).unwrap().parent;
    let four = State { keys: creation_keys(), ..state.clone() };
    let later = State { config_tip_hash: c[3].id, ..state.clone() };
    assert_ne!(state.digest(), four.digest());
    assert_ne!(state.digest(), later.digest());
}
