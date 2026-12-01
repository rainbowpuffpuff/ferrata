//! LEZ v0.4.0's public side for the network session (`net.rs`, feature `lez-040`), ported from the web wallet's
//! `deploy/testnet/web/wallet/lez040.js`, which is checked against vectors LEZ v0.4.0's own crates made
//! (`deploy/testnet/web/wallet/test/fixtures/lez-v040-vectors.json`, `test/conformance040.test.mjs`) and against blocks
//! a LEZ v0.4.0 sequencer applied: the public key tree (`/LEE-Keys/v1/Master/Public`, hardened children, no tweak), a
//! Schnorr key per nonce and its key state (LEZ #1135: an account id is its initial key state's), the transaction
//! message with actor authorities (LEZ #1144) and the fee after the nonces (LEZ #1080), the keyed hash over the next key
//! states, the witness entries and the public transaction. The phrase, the private account ids, BIP-340, the wire form
//! and the fee rule are the rc3 module's (`lezkey.rs`): LEZ v0.4.0 did not change them.
//!
//! On `lez-041` the keyed hash and the signatures are bound to the zone the chain runs in (LEZ #1168: the v0.4 keyed
//! domain, then the zone, then the message hash and the next key states), and the vectors are the v0.4.1 fixture
//! (`lez-v041-vectors.json`, its `zone` field naming the one they are signed for).
//!
//! Secrets (account secrets, signing keys) are zeroized when dropped, have no `Debug` and never leave this module.

use zeroize::Zeroizing;

use crate::lezkey::{hmac512, pad32, sha256, Actor, Fee, Id};

const MASTER_PUBLIC: &[u8] = b"/LEE-Keys/v1/Master/Public";
const CHILD_PUBLIC: &[u8] = b"/LEE-Keys/v1/Child/Public";
const KEY_SEED: &str = "/LEE/v0.3/KeySeed/";
const KEYGEN_SCHNORR: &str = "/LEE/v0.3/KeyGen/Schnorr/";
const KEY_COMMITMENT_SCHNORR: &str = "/LEE/v0.3/KeyCommitment/Schnorr/";
const ACCOUNT_ID_PUBLIC: &str = "/LEE/v0.3/AccountId/Public/";
const ACCOUNT_ID_PUBLIC_SCHNORR: &str = "/LEE/v0.3/AccountId/Public/Schn/";
const MESSAGE_PUBLIC: &str = "/LEE/v0.3/Message/Public/";
#[cfg(not(feature = "lez-041"))]
const KEYED_MESSAGE_PUBLIC: &str = "/LEE/v0.3/KeyedMessage/Public/";
/// LEZ v0.4.1 (LEZ #1168): the keyed domain moved to v0.4 and the zone joined the signed value.
#[cfg(feature = "lez-041")]
const KEYED_MESSAGE_PUBLIC: &str = "/LEE/v0.4/KeyedMessage/Public/";

/// A signing key state's borsh: the key type (`00`, Schnorr) and the commitment to the public key.
pub(crate) type KeyState = [u8; 33];

// ---------------------------------------------------------------------------------------------- the key tree

/// key_tree/keys_public.rs `ChildKeysPublic::root`: the master account secret of a 64-byte BIP-39 seed.
pub(crate) fn master_secret(seed: &[u8; 64]) -> Zeroizing<[u8; 32]> {
    let h = hmac512(MASTER_PUBLIC, seed);
    let mut s = Zeroizing::new([0u8; 32]);
    s.copy_from_slice(&h[..32]);
    s
}

/// key_tree/keys_public.rs `ChildKeysPublic::nth_child`: a hardened child secret, HMAC-SHA-512 keyed by the parent.
pub(crate) fn child_secret(parent: &[u8; 32], cci: u32) -> Zeroizing<[u8; 32]> {
    let mut msg = Vec::with_capacity(CHILD_PUBLIC.len() + 4);
    msg.extend_from_slice(CHILD_PUBLIC);
    msg.extend_from_slice(&cci.to_be_bytes());
    let h = hmac512(parent, &msg);
    let mut s = Zeroizing::new([0u8; 32]);
    s.copy_from_slice(&h[..32]);
    s
}

/// signature/signing_keys.rs `key_seed`: the seed of the account's Schnorr key at `nonce`.
fn key_seed(secret: &[u8; 32], nonce: u128) -> Zeroizing<[u8; 32]> {
    Zeroizing::new(sha256(&[&pad32(KEY_SEED), secret, &[0u8], &nonce.to_le_bytes()]))
}

/// signature/schnorr.rs `Schnorr::keygen`: the first of 256 hash candidates that is a valid scalar, and its x-only key.
fn schnorr_keygen(seed: &[u8; 32]) -> Result<(Zeroizing<[u8; 32]>, [u8; 32]), String> {
    for counter in 0u8..=255 {
        let sk = Zeroizing::new(sha256(&[&pad32(KEYGEN_SCHNORR), seed, &[counter]]));
        if let Ok(k) = k256::schnorr::SigningKey::from_bytes(sk.as_ref()) {
            let pk: [u8; 32] = k.verifying_key().to_bytes().into();
            return Ok((sk, pk));
        }
    }
    Err("none of 256 key candidates is a valid scalar".into())
}

/// signature/signing_keys.rs `signing_key::<Schnorr>`: the account's key at `nonce` (secret, x-only public key).
pub(crate) fn signing_key(secret: &[u8; 32], nonce: u128) -> Result<(Zeroizing<[u8; 32]>, [u8; 32]), String> {
    schnorr_keygen(&key_seed(secret, nonce))
}

/// signature/schnorr.rs `Schnorr::commit`.
fn key_commitment(pk: &[u8; 32]) -> [u8; 32] {
    sha256(&[&pad32(KEY_COMMITMENT_SCHNORR), pk])
}

/// signing_key.rs `SigningKeyState` of the account's key at `nonce`.
pub(crate) fn key_state(secret: &[u8; 32], nonce: u128) -> Result<KeyState, String> {
    let (_, pk) = signing_key(secret, nonce)?;
    let mut s = [0u8; 33];
    s[1..].copy_from_slice(&key_commitment(&pk));
    Ok(s)
}

/// The key state of a Schnorr public key (what a witness entry's key must commit to).
#[cfg(test)]
pub(crate) fn key_state_of(pk: &[u8; 32]) -> KeyState {
    let mut s = [0u8; 33];
    s[1..].copy_from_slice(&key_commitment(pk));
    s
}

/// account.rs `AccountId::for_initial_key`: `None` for a key state that is not a Schnorr one.
pub(crate) fn account_id_for_initial_key(state: &KeyState) -> Option<Id> {
    if state[0] != 0 {
        return None;
    }
    let key_hash = sha256(&[&pad32(ACCOUNT_ID_PUBLIC_SCHNORR), &state[1..]]);
    Some(sha256(&[&pad32(ACCOUNT_ID_PUBLIC), &key_hash]))
}

/// One public account of the phrase on LEZ v0.4.0: `/index`, its secret, its initial key state and id.
pub(crate) struct PublicAccount040 {
    pub index: u32,
    secret: Zeroizing<[u8; 32]>,
    pub initial: KeyState,
    pub id: Id,
}

impl PublicAccount040 {
    /// The account at `/index` of a seed (`ChildKeysPublic::nth_child` of the root, as LEZ v0.4.0's wallet makes it).
    pub(crate) fn at(seed: &[u8; 64], index: u32) -> Result<Self, String> {
        let secret = child_secret(&master_secret(seed), index);
        let initial = key_state(&secret, 0)?;
        let id = account_id_for_initial_key(&initial).ok_or("the initial key state is not a Schnorr one")?;
        Ok(Self { index, secret, initial, id })
    }

    /// Its witness entry over `keyed` (the keyed hash of a message, see [`message_with_keys`]) at `nonce`.
    pub(crate) fn entry(&self, keyed: &[u8; 32], nonce: u128, aux: &[u8; 32]) -> Result<Entry, String> {
        entry(&self.secret, keyed, nonce, aux)
    }
}

/// Public accounts `/0` … `/(n-1)` of a seed, as LEZ v0.4.0's wallet creates them.
pub(crate) fn public_accounts(seed: &[u8; 64], n: u32) -> Result<Vec<PublicAccount040>, String> {
    (0..n).map(|i| PublicAccount040::at(seed, i)).collect()
}

// ---------------------------------------------------------------------------------------------- the message

/// execution_state.rs `Authority`.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub(crate) enum Authority {
    None,
    Signer,
}

/// transaction_message.rs `PublicAccountEvidence`: a never-used account by its initial key, or a PDA.
#[derive(Clone)]
pub(crate) enum Evidence040 {
    /// Not used by the network session (its accounts are admitted by their nonces or as PDAs); tested here.
    #[allow(dead_code)]
    Key(KeyState),
    Pda { program: Id, seed: [u8; 32] },
}

/// `TransactionMessage<PublicExecution>` at LEZ v0.4.0 (transaction_message.rs, public_transaction/message.rs,
/// execution_state.rs `PublicExecutionContext`): no promotions and no private signers in the module's calls.
pub(crate) struct Message040 {
    pub actors: Vec<(Actor, Authority)>,
    pub to: Actor,
    pub data: Vec<u8>,
    pub nonces: Vec<(Id, u128)>,
    pub fee: Option<Fee>,
    pub evidence: Vec<Evidence040>,
}

fn u32le(out: &mut Vec<u8>, n: usize) -> Result<(), String> {
    out.extend_from_slice(&u32::try_from(n).map_err(|_| "a list too long for borsh")?.to_le_bytes());
    Ok(())
}

/// The message's borsh. LEZ's `actor_map` and `nonce_map` refuse any key given twice (DuplicateActor, Nonces); as
/// lez040.js does, a repeat with the same value is dropped here (the map's bytes are those of one) and a conflicting
/// one is refused before anything is signed.
pub(crate) fn encode_message(m: &Message040) -> Result<Vec<u8>, String> {
    let mut actors: Vec<(Actor, Authority)> = Vec::new();
    for (a, auth) in &m.actors {
        match actors.iter().find(|(b, _)| b == a) {
            Some((_, other)) if other != auth => return Err("refused before signing: an actor is declared twice with different authorities".into()),
            Some(_) => {}
            None => actors.push((*a, *auth)),
        }
    }
    actors.sort_by(|x, y| x.0.cmp(&y.0));
    let mut nonces: Vec<(Id, u128)> = Vec::new();
    for (id, n) in &m.nonces {
        match nonces.iter().find(|(j, _)| j == id) {
            Some((_, other)) if other != n => return Err("refused before signing: an account is given two different nonces".into()),
            Some(_) => {}
            None => nonces.push((*id, *n)),
        }
    }
    nonces.sort_by(|x, y| x.0.cmp(&y.0));
    let mut out = Vec::new();
    u32le(&mut out, actors.len())?;
    for (a, auth) in &actors {
        out.extend_from_slice(&a.account);
        out.extend_from_slice(&a.program);
        out.push(match auth {
            Authority::None => 0,
            Authority::Signer => 1,
        });
    }
    u32le(&mut out, nonces.len())?; // the authorized accounts: the nonce map's keys, in its order
    for (id, _) in &nonces {
        out.extend_from_slice(id);
    }
    u32le(&mut out, 0)?; // promotions
    u32le(&mut out, 0)?; // private signers
    out.extend_from_slice(&m.to.account);
    out.extend_from_slice(&m.to.program);
    u32le(&mut out, m.data.len())?;
    out.extend_from_slice(&m.data);
    u32le(&mut out, nonces.len())?;
    for (id, n) in &nonces {
        out.extend_from_slice(id);
        out.extend_from_slice(&n.to_le_bytes());
    }
    match &m.fee {
        Some(f) => {
            out.push(1);
            out.extend_from_slice(&f.payer);
            out.extend_from_slice(&f.gas_limit.to_le_bytes());
            out.extend_from_slice(&f.tip.to_le_bytes());
            out.extend_from_slice(&f.max_fee.to_le_bytes());
        }
        None => out.push(0),
    }
    u32le(&mut out, m.evidence.len())?;
    for e in &m.evidence {
        match e {
            Evidence040::Key(k) => {
                out.push(0);
                out.extend_from_slice(k);
            }
            Evidence040::Pda { program, seed } => {
                out.push(1);
                out.extend_from_slice(program);
                out.extend_from_slice(seed);
            }
        }
    }
    Ok(out)
}

/// transaction_message.rs `TransactionMessage::hash_under` (public domain).
pub(crate) fn message_hash(message: &[u8]) -> [u8; 32] {
    sha256(&[&pad32(MESSAGE_PUBLIC), message])
}

/// transaction_message.rs `hash_with_keys`: what every signer signs, the message's hash and every next key state (in
/// the signers' account-id order).
#[cfg(not(feature = "lez-041"))]
pub(crate) fn message_with_keys(message: &[u8], next: &[KeyState]) -> [u8; 32] {
    let prefix = pad32(KEYED_MESSAGE_PUBLIC);
    let h = message_hash(message);
    let mut parts: Vec<&[u8]> = vec![&prefix, &h];
    for k in next {
        parts.push(k);
    }
    sha256(&parts)
}

/// transaction_message.rs `hash_with_keys` at LEZ v0.4.1 (LEZ #1168): the v0.4 keyed domain, the zone the chain runs
/// in, the message's hash and every next key state (in the signers' account-id order). The zone is an argument, never
/// a default: a caller that cannot name its zone does not sign.
#[cfg(feature = "lez-041")]
pub(crate) fn message_with_keys(message: &[u8], zone: &[u8; 32], next: &[KeyState]) -> [u8; 32] {
    let prefix = pad32(KEYED_MESSAGE_PUBLIC);
    let h = message_hash(message);
    let mut parts: Vec<&[u8]> = vec![&prefix, zone, &h];
    for k in next {
        parts.push(k);
    }
    sha256(&parts)
}

// ---------------------------------------------------------------------------------------------- witnesses

/// public_transaction/witness_set.rs `WitnessEntry`: the authentication data and the next key state.
pub(crate) struct Entry {
    pub auth_data: Vec<u8>,
    pub next: KeyState,
}

/// signing_keys.rs `Signer::{auth_data, next}`: at nonce 0 the initial key state, then the BIP-340 signature by the
/// nonce's key over `keyed`, then that key; and the key state the account moves to.
fn entry(secret: &[u8; 32], keyed: &[u8; 32], nonce: u128, aux: &[u8; 32]) -> Result<Entry, String> {
    if nonce == u128::MAX {
        return Err("the next public-account nonce overflows u128".into());
    }
    let (sk, pk) = signing_key(secret, nonce)?;
    let mut auth_data = Vec::with_capacity(129);
    if nonce == 0 {
        auth_data.extend_from_slice(&key_state(secret, 0)?);
    }
    auth_data.extend_from_slice(&crate::lezkey::sign(&sk, keyed, aux)?);
    auth_data.extend_from_slice(&pk);
    Ok(Entry { auth_data, next: key_state(secret, nonce + 1)? })
}

/// The next key state of the account of `secret` after `nonce` (what its witness entry will name).
pub(crate) fn next_key_state(secret_of: &PublicAccount040, nonce: u128) -> Result<KeyState, String> {
    if nonce == u128::MAX {
        return Err("the next public-account nonce overflows u128".into());
    }
    key_state(&secret_of.secret, nonce + 1)
}

/// The size of a signer's entry in the transaction: auth data (with its length prefix) and the next key state.
pub(crate) fn entry_size(nonce: u128) -> usize {
    4 + if nonce == 0 { 33 + 64 + 32 } else { 64 + 32 } + 33
}

/// transaction.rs `PublicTransaction`'s borsh: the message, then the witness entries (in account-id order).
pub(crate) fn encode_transaction(message: &[u8], entries: &[Entry]) -> Result<Vec<u8>, String> {
    let mut out = message.to_vec();
    u32le(&mut out, entries.len())?;
    for e in entries {
        u32le(&mut out, e.auth_data.len())?;
        out.extend_from_slice(&e.auth_data);
        out.extend_from_slice(&e.next);
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::Value;

    /// LEZ's own vectors: v0.4.0's (committed), or on `lez-041` the v0.4.1 fixture the generator writes beside it
    /// (its messages are the same; its keyed hashes and signatures are bound to the zone, LEZ #1168).
    fn vectors() -> Value {
        let file = if cfg!(feature = "lez-041") { "lez-v041-vectors.json" } else { "lez-v040-vectors.json" };
        let path = format!("{}/../../../../deploy/testnet/web/wallet/test/fixtures/{file}", env!("CARGO_MANIFEST_DIR"));
        let bytes = match std::fs::read(&path) {
            Ok(b) => b,
            Err(e) => {
                // The v0.4.1 fixture is generated by the vectors tool in its v0.4.1 mode (NOTES.md names the
                // command); until it is, its tests skip rather than fail.
                assert!(cfg!(feature = "lez-041"), "{file}: {e}");
                eprintln!("skipped: {file} has not been generated yet");
                return Value::Null;
            }
        };
        serde_json::from_slice(&bytes).expect("JSON")
    }

    /// The zone the v0.4.1 vectors are signed for (absent on v0.4.0's, which sign no zone).
    #[cfg(feature = "lez-041")]
    fn zone_of(p: &Value) -> [u8; 32] {
        unhex(&p["zone"])
    }

    fn unhex<const N: usize>(v: &Value) -> [u8; N] {
        let s = v.as_str().expect("hex");
        let b: Vec<u8> = (0..s.len()).step_by(2).map(|i| u8::from_str_radix(&s[i..i + 2], 16).unwrap()).collect();
        b.try_into().expect("length")
    }

    fn bytes(v: &Value) -> Vec<u8> {
        let s = v.as_str().expect("hex");
        (0..s.len()).step_by(2).map(|i| u8::from_str_radix(&s[i..i + 2], 16).unwrap()).collect()
    }

    fn hexs(b: &[u8]) -> String {
        b.iter().map(|x| format!("{x:02x}")).collect()
    }

    fn num(v: &Value) -> u128 {
        v.as_str().map(|s| s.parse().unwrap()).or_else(|| v.as_u64().map(u128::from)).expect("a number")
    }

    #[test]
    fn the_key_tree_and_every_nonce_key_are_lez_v040s() {
        let v = vectors();
        if v.is_null() { return; }
        let seed: [u8; 64] = unhex(&v["keys"]["seed"]);
        let mut checked = 0;
        for node in v["keys"]["nodes"].as_array().unwrap() {
            let path = node["path"].as_str().unwrap();
            let mut secret = master_secret(&seed);
            for part in path.trim_start_matches('/').split('/').filter(|p| !p.is_empty()) {
                secret = child_secret(&secret, part.parse().unwrap());
            }
            assert_eq!(hexs(secret.as_ref()), node["secret"].as_str().unwrap(), "{path}");
            for k in node["keys"].as_array().unwrap() {
                let nonce = num(&k["nonce"]);
                let (sk, pk) = signing_key(&secret, nonce).unwrap();
                assert_eq!(hexs(sk.as_ref()), k["sk"].as_str().unwrap(), "{path} nonce {nonce}");
                assert_eq!(hexs(&pk), k["pk"].as_str().unwrap(), "{path} nonce {nonce}");
                assert_eq!(hexs(&key_commitment(&pk)), k["key_commitment"].as_str().unwrap());
                assert_eq!(hexs(&key_state(&secret, nonce).unwrap()), k["key_state"].as_str().unwrap());
            }
            let initial = key_state(&secret, 0).unwrap();
            assert_eq!(hexs(&initial), node["initial_key"].as_str().unwrap(), "{path}");
            assert_eq!(hexs(&account_id_for_initial_key(&initial).unwrap()), node["account_id"]["hex"].as_str().unwrap(), "{path}");
            checked += 1;
        }
        assert!(checked >= 5);
        // `PublicAccount040::at` is the root's child at the index.
        let a1 = PublicAccount040::at(&seed, 1).unwrap();
        let node1 = v["keys"]["nodes"].as_array().unwrap().iter().find(|n| n["path"] == "/1").unwrap();
        assert_eq!(hexs(&a1.id), node1["account_id"]["hex"].as_str().unwrap());
        // A key state of another type names no account.
        let mut other = a1.initial;
        other[0] = 1;
        assert_eq!(account_id_for_initial_key(&other), None);
    }

    #[test]
    fn every_public_vector_message_entry_and_transaction_is_lez_v040s() {
        let v = vectors();
        if v.is_null() { return; }
        let mut checked = 0;
        for p in v["public"].as_array().unwrap() {
            let name = p["name"].as_str().unwrap();
            let parts = &p["parts"];
            let actor = |a: &Value| Actor { account: unhex(&a["account"]), program: unhex(&a["program"]) };
            if !parts["promotions"].as_array().map_or(true, Vec::is_empty) || !parts["private_signers"].as_array().map_or(true, Vec::is_empty) {
                continue; // the module's calls carry neither; lez040.js covers them
            }
            let m = Message040 {
                actors: parts["actors"].as_array().unwrap().iter().map(|a| (actor(&a["actor"]), match a["authority"].as_str().unwrap() {
                    "signer" => Authority::Signer,
                    "none" => Authority::None,
                    other => panic!("authority {other}"),
                })).collect(),
                to: actor(&parts["to"]),
                data: bytes(&parts["data"]),
                nonces: parts["nonces"].as_array().unwrap().iter().map(|n| (unhex(&n[0]), num(&n[1]))).collect(),
                fee: parts["fee"].as_object().map(|f| Fee {
                    payer: unhex(&f["payer"]),
                    gas_limit: num(&f["gas_limit"]) as u64,
                    tip: num(&f["tip"]) as u64,
                    max_fee: num(&f["max_fee"]),
                }),
                evidence: parts["evidence"].as_array().unwrap().iter().map(|e| match e.get("key") {
                    Some(k) => Evidence040::Key(unhex(k)),
                    None => Evidence040::Pda { program: unhex(&e["pda"]["program"]), seed: unhex(&e["pda"]["seed"]) },
                }).collect(),
            };
            let message = encode_message(&m).unwrap();
            assert_eq!(hexs(&message), p["message"].as_str().unwrap(), "{name}: the message");
            // The signers' next key states, in account-id order, and the keyed hash over them.
            let mut signers: Vec<(Zeroizing<[u8; 32]>, u128)> = p["signers"].as_array().unwrap().iter()
                .map(|s| (Zeroizing::new(unhex::<32>(&s["secret"])), num(&s["nonce"]))).collect();
            signers.sort_by_key(|(s, _)| account_id_for_initial_key(&key_state(s, 0).unwrap()).unwrap());
            let next: Vec<KeyState> = signers.iter().map(|(s, n)| key_state(s, n + 1).unwrap()).collect();
            let want_next: Vec<String> = p["next_keys"].as_array().unwrap().iter().map(|k| k.as_str().unwrap().to_string()).collect();
            assert_eq!(next.iter().map(|k| hexs(k)).collect::<Vec<_>>(), want_next, "{name}: the next key states");
            #[cfg(feature = "lez-041")]
            let keyed = message_with_keys(&message, &zone_of(p), &next);
            #[cfg(not(feature = "lez-041"))]
            let keyed = message_with_keys(&message, &next);
            assert_eq!(hexs(&keyed), p["message_with_keys"].as_str().unwrap(), "{name}: the keyed hash");
            // Each recorded entry: its layout, its signature valid under the signer's nonce key over the keyed hash.
            let recorded: Vec<Entry> = p["witness_entries"].as_array().unwrap().iter()
                .map(|e| Entry { auth_data: bytes(&e["auth_data"]), next: unhex(&e["next"]) }).collect();
            assert_eq!(recorded.len(), signers.len(), "{name}");
            for ((secret, nonce), e) in signers.iter().zip(&recorded) {
                let (_, pk) = signing_key(secret, *nonce).unwrap();
                let at = if *nonce == 0 {
                    assert_eq!(&e.auth_data[..33], &key_state(secret, 0).unwrap()[..], "{name}: the initial key state");
                    33
                } else {
                    0
                };
                assert_eq!(e.auth_data.len(), at + 96, "{name}");
                assert_eq!(&e.auth_data[at + 64..], &pk[..], "{name}: the nonce's public key");
                let sig = k256::schnorr::Signature::try_from(&e.auth_data[at..at + 64]).unwrap();
                k256::schnorr::VerifyingKey::from_bytes(&pk).unwrap().verify_raw(&keyed, &sig).expect("a valid signature");
                assert_eq!(e.next, key_state(secret, nonce + 1).unwrap());
                assert_eq!(entry_size(*nonce), 4 + e.auth_data.len() + 33);
                // An entry made here verifies the same way (its auxiliary randomness is ours, so its bytes differ).
                let made = entry(secret, &keyed, *nonce, &[7u8; 32]).unwrap();
                assert_eq!((made.auth_data.len(), made.next), (e.auth_data.len(), e.next));
                assert_eq!(&made.auth_data[..at], &e.auth_data[..at]);
            }
            // The transaction from the message and the recorded entries is the vector's, byte for byte, and its hash.
            let tx = encode_transaction(&message, &recorded).unwrap();
            assert_eq!(hexs(&tx), p["tx"].as_str().unwrap(), "{name}: the transaction");
            assert_eq!(hexs(&sha256(&[&tx])), p["tx_hash"].as_str().unwrap(), "{name}: its hash");
            let (wire, hash) = crate::lezkey::wire(&tx);
            assert_eq!((wire.as_str(), hash.as_str()), (p["wire"].as_str().unwrap(), p["wire_hash"].as_str().unwrap()), "{name}: the wire");
            checked += 1;
        }
        assert_eq!(checked, 3);
    }

    #[test]
    fn conflicting_repeats_are_refused_and_identical_ones_dropped() {
        let a = Actor { account: [1; 32], program: [0; 32] };
        let base = |actors: Vec<(Actor, Authority)>, nonces: Vec<(Id, u128)>| Message040 {
            actors, to: a, data: vec![9], nonces, fee: None, evidence: vec![],
        };
        assert!(encode_message(&base(vec![(a, Authority::Signer), (a, Authority::None)], vec![])).unwrap_err().contains("authorities"));
        assert!(encode_message(&base(vec![], vec![([1; 32], 0), ([1; 32], 1)])).unwrap_err().contains("two different nonces"));
        assert_eq!(encode_message(&base(vec![(a, Authority::Signer), (a, Authority::Signer)], vec![([1; 32], 4), ([1; 32], 4)])).unwrap(),
                   encode_message(&base(vec![(a, Authority::Signer)], vec![([1; 32], 4)])).unwrap());
        assert!(entry(&[3; 32], &[0; 32], u128::MAX, &[0; 32]).is_err());
    }
}
