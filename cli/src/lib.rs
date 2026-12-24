//! `ferrata`: the user's and the relayer's tool for the Ferrata bridge (prototype, unaudited).
//!
//! * [`seed`]: the seed file; LEZ's wallet keys, the bridge seed, `kAuth`, `kView`, destinations.
//! * [`eth`]: the vault's calls and events, a keystore signer, the verified deposit list.
//! * [`lez`]: the zone's history, the claim and burn calls with the program's own checks, and
//!   submission through LEZ's wallet library.
//! * [`scan`]: recovery from the seed alone; [`burns`]: the burn-counter journal (a counter never given to two burns);
//!   [`deposits`]: the deposit journal (a deposit sent once is not sent again by a run that did not see it land).
//! * [`release`]: the release witness, journal, guest run and vault call.
//! * [`relayer`]: the relayer daemon's checks and calls: releases and rule (B) checkpoints on the
//!   vault, root imports and the gas drop on LEZ; [`relayerd`]: the daemon itself (`ferrata-relayer`,
//!   and `ferrata_relayer_module`, which runs the same code).
//! * [`codes`], [`units`]: refusals with their codes and meanings; amounts with decimals.
//!
//! The feature `lez-wallet` (default) adds LEZ's wallet library: [`seed`], [`scan`], [`flow`], the
//! sequencer endpoint ([`lez::Sequencer`]) and the `ferrata` binary.

#![forbid(unsafe_code)]

#[cfg(feature = "lez-wallet")]
pub mod attest;
#[cfg(feature = "lez-wallet")]
pub mod burns;
pub mod codes;
pub mod deposits;
pub mod eth;
pub mod gasdrop_net;
#[cfg(feature = "lez-wallet")]
pub mod flow;
pub mod lez;
pub mod lezver;
pub mod logos_eth;
pub mod logos_send;
pub mod privacy;
pub mod prover;
pub mod relayer;
pub mod relayerd;
pub mod release;
#[cfg(feature = "lez-wallet")]
pub mod scan;
#[cfg(feature = "lez-wallet")]
pub mod seed;
pub mod units;

/// `0x`-prefixed hex.
pub fn hx(bytes: &[u8]) -> String {
    format!("0x{}", hex::encode(bytes))
}

/// 32 bytes from hex (with or without `0x`).
pub fn h32(text: &str) -> anyhow::Result<[u8; 32]> {
    let bytes = hex::decode(text.trim().trim_start_matches("0x"))?;
    bytes.try_into().map_err(|_| anyhow::anyhow!("not 32 bytes: {text}"))
}

/// A LEZ account id from its 32-byte hex.
pub fn account(text: &str) -> anyhow::Result<lee::AccountId> {
    Ok(lee::AccountId::new(h32(text)?))
}
