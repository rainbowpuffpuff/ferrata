//! The seed file and everything derived from it.
//!
//! The seed file holds the BIP-39 mnemonic of the user's LEZ wallet (LEZ's own format: the wallet
//! derives its 64-byte seed with an empty passphrase, `SeedHolder::from_mnemonic(m, "")`). From it:
//!
//! * the LEZ wallet keys, with LEZ's own key trees (`key_protocol`): public account `/a` and private
//!   account `/a` are the `a`-th children of the roots, as the wallet creates them;
//! * the bridge seed, `HMAC-SHA256(seed64, "ferrata/bridge-seed/v1")`: a label of Ferrata's own,
//!   disjoint from LEZ's `/LEE-Keys/v1/…` and `LEE_seed` labels, so no LEZ key equals a bridge key;
//! * `kAuth` and `kView` from the bridge seed (SPEC-v2 §2, `ferrata_bridge_core::derive_keys`).
//!
//! Every deposit's destination is one of the first `gap` accounts of either kind, so a wallet that
//! kept nothing finds its deposits again from the seed alone (022 F.9, R.5).

use std::{fs, path::Path};

use anyhow::{anyhow, Context as _, Result};
use bip39::Mnemonic;
use ferrata_bridge_core::{derive_keys, hmac_sha256, inbound::DestKind, BridgeKeys, Hash};
use key_protocol::key_management::{
    key_tree::{chain_index::ChainIndex, KeyTreePrivate, KeyTreePublic},
    secret_holders::SeedHolder,
};
use lee::AccountId;
#[cfg(not(feature = "lez-040"))]
use lee::PrivateKey;

/// The label of the bridge seed.
pub const BRIDGE_SEED_LABEL: &[u8] = b"ferrata/bridge-seed/v1";

/// How many accounts of each kind a deposit's destination is searched among, by default.
pub const DEFAULT_GAP: u32 = 8;

/// A private account's secret keys as LEZ's `KeyChain` holds them: the authorization secret key and
/// the viewing key's seed `(d, z)`.
pub type PrivateSecrets = ([u8; 32], [u8; 32], [u8; 32]);

/// The label of a deposit's claim delay under the bridge seed.
pub const CLAIM_DELAY_LABEL: &[u8] = b"ferrata/claim-delay/v1";

/// A public account's signing secret as LEZ's wallet holds it: its private key up to v0.4.0-rc3; from v0.4.0 the
/// secret its per-nonce keys derive from (LEZ #1135).
#[cfg(not(feature = "lez-040"))]
pub type PublicSecret = PrivateKey;
#[cfg(feature = "lez-040")]
pub type PublicSecret = lee::signature::PublicAccountSecret;

/// One public LEZ account of the wallet.
#[derive(Clone)]
pub struct PublicAccount {
    pub index: u32,
    pub id: AccountId,
    pub key: PublicSecret,
}

impl PublicAccount {
    /// The account's typed initial key as LEZ v0.4.0's own wallet prints it ("With initial key …"; LEZ #1135): 66 hex,
    /// the key type byte (`00`, Schnorr) and the commitment to the account's nonce-0 key. The account id is made from
    /// it, and a never-used account is paid by it (LEZ's wallet `--to-initial-key`, `ik:`; the test network's faucet
    /// on v0.4.0). `None` before v0.4.0, where an account is named by its id alone.
    pub fn initial_key_hex(&self) -> Option<String> {
        #[cfg(feature = "lez-040")]
        return Some(lee::signature::initial_key(&self.key).to_string());
        #[cfg(not(feature = "lez-040"))]
        None
    }
}

/// The seed and what the tool derives from it. No `Debug`: it must not end up in a log.
pub struct Seed {
    mnemonic: Mnemonic,
    seed64: [u8; 64],
}

impl Seed {
    /// Reads the mnemonic from `path`. Warns (on stderr) if the file is readable by others.
    pub fn from_file(path: &Path) -> Result<Self> {
        let text = fs::read_to_string(path).with_context(|| format!("reading the seed file {}", path.display()))?;
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt as _;
            if let Ok(meta) = fs::metadata(path) {
                if meta.permissions().mode() & 0o077 != 0 {
                    eprintln!("warning: the seed file {} is readable by other users (chmod 600 it)", path.display());
                }
            }
        }
        Self::from_phrase(text.trim())
    }

    /// From the mnemonic words.
    pub fn from_phrase(phrase: &str) -> Result<Self> {
        let mnemonic: Mnemonic =
            phrase.parse().map_err(|e| anyhow!("the seed file does not hold a BIP-39 mnemonic: {e}"))?;
        let seed64 = mnemonic.to_seed("");
        Ok(Self { mnemonic, seed64 })
    }

    /// The mnemonic (for LEZ's wallet storage).
    pub fn mnemonic(&self) -> &Mnemonic {
        &self.mnemonic
    }

    /// `HMAC-SHA256(seed64, "ferrata/bridge-seed/v1")`.
    pub fn bridge_seed(&self) -> Hash {
        hmac_sha256(&self.seed64, BRIDGE_SEED_LABEL)
    }

    /// `kAuth` and `kView` as keyed HMAC states.
    pub fn bridge_keys(&self) -> BridgeKeys {
        BridgeKeys::from_bridge_seed(&self.bridge_seed())
    }

    /// `(kAuth, kView)` as bytes (for `keys --show-secrets` and the tests).
    pub fn bridge_key_bytes(&self) -> (Hash, Hash) {
        derive_keys(&self.bridge_seed())
    }

    fn holder(&self) -> SeedHolder {
        SeedHolder::from_mnemonic(&self.mnemonic, "")
    }

    /// Public accounts `/0` … `/(n-1)`, as LEZ's wallet creates them from this seed.
    pub fn public_accounts(&self, n: u32) -> Result<Vec<PublicAccount>> {
        let mut tree = KeyTreePublic::new(&self.holder());
        let mut out = Vec::new();
        for index in 0..n {
            let (id, _) = tree
                .generate_new_public_node(&ChainIndex::root())
                .ok_or_else(|| anyhow!("LEZ's key tree refused public account /{index}"))?;
            let node = tree.get_node(id).ok_or_else(|| anyhow!("public account /{index} is not in the tree"))?;
            #[cfg(not(feature = "lez-040"))]
            let key: PublicSecret = {
                let key: &PrivateKey = node.into();
                key.clone()
            };
            #[cfg(feature = "lez-040")]
            let key: PublicSecret = node.secret.clone();
            out.push(PublicAccount { index, id, key });
        }
        Ok(out)
    }

    /// Private account ids `/0` … `/(n-1)`, as LEZ's wallet creates them from this seed.
    pub fn private_account_ids(&self, n: u32) -> Result<Vec<AccountId>> {
        let mut tree = KeyTreePrivate::new(&self.holder());
        let mut out = Vec::new();
        for index in 0..n {
            let chain_index = tree
                .create_private_accounts_key_node(&ChainIndex::root())
                .ok_or_else(|| anyhow!("LEZ's key tree refused private account /{index}"))?;
            let node =
                tree.key_map.get(&chain_index).ok_or_else(|| anyhow!("private account /{index} is not in the tree"))?;
            let (kind, _) =
                node.value.1.first_key_value().ok_or_else(|| anyhow!("private account /{index} has no account"))?;
            out.push(AccountId::for_private_account(
                &node.value.0.nullifier_public_key,
                &node.value.0.viewing_public_key,
                kind,
            ));
        }
        Ok(out)
    }

    /// The candidate destinations of recovery: `(kind, a) -> account id`, `a < gap`.
    /// The secret keys of private accounts `/0 … /n-1` as LEZ's `KeyChain` holds them: the
    /// authorization secret key and the viewing key's seed `(d, z)`. The LEZ wallet proves with
    /// them; the end-to-end test hands them to the harness, which proves as the wallet does.
    pub fn private_account_secrets(&self, n: u32) -> Result<Vec<PrivateSecrets>> {
        let mut tree = KeyTreePrivate::new(&self.holder());
        let mut out = Vec::new();
        for index in 0..n {
            let chain_index = tree
                .create_private_accounts_key_node(&ChainIndex::root())
                .ok_or_else(|| anyhow!("LEZ's key tree refused private account /{index}"))?;
            let node =
                tree.key_map.get(&chain_index).ok_or_else(|| anyhow!("private account /{index} is not in the tree"))?;
            let holder = &node.value.0.private_key_holder;
            out.push((holder.authorization_secret_key.0, holder.viewing_secret_key.d, holder.viewing_secret_key.z));
        }
        Ok(out)
    }

    /// How long a claim of the deposit with nullifier `n` is held after the deposit, in hours (1 to
    /// 12; RFP-022 U.05, "delayed submission"). The mini-app draws it at random per deposit; the tool
    /// derives it from the bridge seed, so it is the same on every run and after a restore, and no
    /// one without the seed can predict it.
    pub fn claim_delay_hours(&self, n: &Hash) -> u64 {
        let h = hmac_sha256(&self.bridge_seed(), &[CLAIM_DELAY_LABEL, n.as_slice()].concat());
        let mut first = [0u8; 8];
        first.copy_from_slice(&h[..8]);
        1 + u64::from_be_bytes(first) % 12
    }

    pub fn destinations(&self, gap: u32) -> Result<Destinations> {
        let public = self.public_accounts(gap)?.into_iter().map(|a| *a.id.value()).collect();
        let private = self.private_account_ids(gap)?.into_iter().map(|id| *id.value()).collect();
        Ok(Destinations { public, private })
    }
}

/// The wallet's first `gap` destinations of each kind.
#[derive(Clone, Debug)]
pub struct Destinations {
    pub public: Vec<Hash>,
    pub private: Vec<Hash>,
}

impl Destinations {
    pub fn gap(&self) -> u32 {
        self.public.len() as u32
    }

    pub fn of(&self, kind: DestKind, a: u32) -> Hash {
        match kind {
            DestKind::Public => self.public[a as usize],
            DestKind::Private => self.private[a as usize],
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// BIP-39's all-`abandon` test phrase: a published test value, never a wallet.
    pub const TEST_PHRASE: &str =
        "abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about";

    #[test]
    fn derivations_are_deterministic_and_disjoint() {
        let a = Seed::from_phrase(TEST_PHRASE).unwrap();
        let b = Seed::from_phrase(TEST_PHRASE).unwrap();
        assert_eq!(a.bridge_seed(), b.bridge_seed());
        let (k_auth, k_view) = a.bridge_key_bytes();
        assert_ne!(k_auth, k_view);
        let pubs = a.public_accounts(3).unwrap();
        assert_eq!(pubs.len(), 3);
        assert_ne!(pubs[0].id, pubs[1].id);
        assert_eq!(pubs[2].id, b.public_accounts(3).unwrap()[2].id);
        let privs = a.private_account_ids(2).unwrap();
        assert_ne!(privs[0], privs[1]);
        assert!(!pubs.iter().any(|p| privs.contains(&p.id)));
        // The bridge seed is not any LEZ secret key.
        assert!(pubs.iter().all(|p| *p.key.value() != a.bridge_seed()));
        assert!(Seed::from_phrase("not a mnemonic").is_err());
    }

    /// On v0.4.0 each public account has a typed initial key (66 hex, `00` then the nonce-0 key's commitment), and its
    /// id is the one LEZ makes from that key. The expected values for accounts /0 and /1 of the test phrase are the
    /// web wallet's (deploy/testnet/web/wallet/lez040.js `deriveNode`, `initialKey`), an implementation of its own: /0's
    /// id is the account a LEZ v0.4.0 sequencer credited in cli/results/v040-standalone-1 (its recipient).
    #[test]
    fn public_accounts_have_their_initial_key_on_v040_only() {
        let seed = Seed::from_phrase(TEST_PHRASE).unwrap();
        let pubs = seed.public_accounts(2).unwrap();
        #[cfg(feature = "lez-040")]
        {
            let expect = [
                (
                    "c2871cfce41a841463e12480dbad2d47ec653c5d98d766fb18296b1920501363",
                    "000537b6dc1db5e86d0ef9b254ffd13856a4647cfb41a0526d50e9a43435286381",
                ),
                (
                    "af0b60ec10779251ac52d66cbc4ef40b12473b4801b1980a7af221eb7bc49b20",
                    "00dd2dad3b22997e13b5ea54aabca9ade2dbbc48590fc960d2036ebec62f3c77d6",
                ),
            ];
            for (a, (id, ik)) in pubs.iter().zip(expect) {
                assert_eq!(crate::hx(a.id.value()), format!("0x{id}"), "account /{}", a.index);
                assert_eq!(a.initial_key_hex().expect("v0.4.0 has initial keys"), ik, "account /{}", a.index);
                let state = lee::signature::initial_key(&a.key);
                assert_eq!(AccountId::for_initial_key(&state), Some(a.id), "LEZ makes the id from the initial key");
            }
        }
        #[cfg(not(feature = "lez-040"))]
        assert!(pubs.iter().all(|a| a.initial_key_hex().is_none()));
    }
}
