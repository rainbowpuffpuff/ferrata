//! The zone read from its own blocks: every burn of the bridge's configuration in the order the checkpoint counts them,
//! the burns LEZ refused, and the claims made.
//!
//! A release proves its burn against the burn tree of an accepted checkpoint. The checkpoint program appends one leaf for
//! each burn the zone applied: every `Burn` message of the configuration that a public actor of the bridge program
//! executed, in the order of the transactions and of the calls inside one, in the transactions whose receipt says they
//! succeeded (`checkpoint-core`, `link_block` and `apply_message`). LEZ's blocks also hold the transactions it refused
//! (their fee is charged), and those burns have no leaf. So the blocks are parsed here with that same crate, staged from
//! the repository, and the same rule is applied: a block's id follows the last one's, its hash is recomputed from its
//! contents, and it names the block before it.
//!
//! The same pass finds the claims, as the `ferrata` tool's history does (cli/src/lez.rs `history`): the nullifiers that
//! plaintext claims publish, and the accounts that applied private transactions name with the bridge program (a private
//! claim's nullifier account among them). The network's RPC is asked for ranges of blocks only, never for one deposit or
//! one burn of this wallet.
//!
//! What this does not check: that the zone's sequencer signed the blocks. An RPC that leaves burns out makes a release
//! fail before anything is proven (its burn root is not the vault's), and hides positions; it cannot move funds.
use std::collections::HashSet;

#[cfg(not(feature = "lez-040"))]
use checkpoint_core::lez as block;
#[cfg(feature = "lez-040")]
use checkpoint_core::lez_0_4_0 as block;
use checkpoint_core::wire::BridgeMessage as Wire;
use ferrata_bridge_core::inbound::{self, DestKind};
use ferrata_bridge_core::tree::IncrementalTree;
use ferrata_bridge_core::{outbound, Address, Hash, U256};
use ferrata_lez_bridge_wire as bw;
use ferrata_wallet::deployed;

use block::{Actor, Origin, TxKind};

/// Whose history a scan reads: the bridge program's account, its configuration, and the vault that is paired with it.
pub(crate) struct Of {
    pub program: Hash,
    pub config_id: Hash,
    pub chain_id: U256,
    pub vault: Address,
}

/// The zone's history under one configuration, up to and without block `next`.
#[derive(Clone, Debug, Default)]
pub(crate) struct Scan {
    /// The next block to take.
    pub next: u64,
    /// The hash of the block before it (none before the first one taken).
    last: Option<Hash>,
    /// Every burn the zone applied, in order: the k-th is leaf k of the checkpoint's burn tree.
    pub applied: Vec<bw::Note>,
    /// Burns in transactions a block holds though LEZ refused them. Nothing was burnt, but each tag is used: its memo is
    /// public in the block, and a second memo under the same tag would be encrypted with the same key stream.
    pub refused: Vec<bw::Note>,
    /// The nullifiers of the plaintext claims against this vault.
    pub claimed: HashSet<Hash>,
    /// The accounts applied private transactions name with the bridge program.
    pub touched: HashSet<Hash>,
}

/// Why a block was not taken. The scan stays as it was.
#[derive(Debug)]
pub(crate) enum Fault {
    /// It does not follow the last block taken: the chain behind the RPC is another one than before.
    Moved(String),
    /// It is not the block asked for, or not a block at all.
    Bad(String),
}

/// An actor in a transaction's public context: its account, its program and, from LEZ v0.4.0, its authority.
const CONTEXT_ACTOR: usize = if cfg!(feature = "lez-040") { 65 } else { 64 };

/// The calls that public actors of `program` executed, and the private transactions, each with its place in the block.
struct Seen<'p, 'a> {
    program: &'p Hash,
    calls: Vec<(u32, &'a [u8])>,
    private: Vec<(u32, &'a [u8])>,
}

impl<'a> block::Visitor<'a> for Seen<'_, 'a> {
    fn tx(&mut self, index: u32, kind: TxKind, bytes: &'a [u8]) {
        if kind == TxKind::PrivacyPreserving {
            self.private.push((index, bytes));
        }
    }

    fn call(&mut self, index: u32, origin: Origin, _from: Option<Actor<'a>>, to: Actor<'a>, message: &'a [u8]) {
        if to.program_account_id == self.program && origin.is_public_execution() {
            self.calls.push((index, message));
        }
    }
}

/// The accounts a parsed transaction's public context names with `program` (its tag, then `actors`, the context's first
/// field, in both layouts).
fn context_accounts<'a>(tx: &'a [u8], program: &'a Hash) -> impl Iterator<Item = Hash> + 'a {
    let count = tx.get(1..5).map_or(0, |n| u32::from_le_bytes(n.try_into().expect("4 bytes")) as usize);
    tx.get(5..)
        .unwrap_or(&[])
        .chunks_exact(CONTEXT_ACTOR)
        .take(count)
        .filter(move |actor| actor[32..64] == program[..])
        .map(|actor| actor[..32].try_into().expect("32 bytes"))
}

/// Block `at` of this LEZ from its bytes, `seen` told of what it holds: refused when it is another block, or when its hash is
/// not the hash of its contents.
fn parsed<'a>(bytes: &'a [u8], at: u64, seen: &mut impl block::Visitor<'a>) -> Result<block::BlockSummary, String> {
    let summary = block::parse_block(bytes, seen).map_err(|e| format!("block {at} does not read as a block of this LEZ: {e:?}"))?;
    if summary.header.block_id != at {
        return Err(format!("the network's RPC gave block {} where block {at} belongs", summary.header.block_id));
    }
    let hash = block::hash_parsed_block(bytes).map_err(|e| format!("block {at}: {e:?}"))?;
    if hash != summary.header.hash {
        return Err(format!("block {at}'s hash is not the hash of its contents"));
    }
    Ok(summary)
}

/// Whether block `at` says that the transaction named `hash` reverted. LEZ puts a reverted transaction in its block as
/// well (its fee is charged) and says for each whether its calls were applied. `None`: the block does not hold it.
pub(crate) fn reverted_in(bytes: &[u8], at: u64, hash: &Hash) -> Result<Option<bool>, String> {
    struct Find<'h> {
        hash: &'h Hash,
        found: Option<u32>,
    }
    impl<'a> block::Visitor<'a> for Find<'_> {
        fn tx(&mut self, index: u32, _kind: TxKind, bytes: &'a [u8]) {
            // LEZ names a transaction by the hash of its bytes, without the tag of its kind before them.
            if bytes.get(1..).is_some_and(|tx| crate::lezkey::sha256(&[tx]) == *self.hash) {
                self.found = Some(index);
            }
        }
    }
    let mut find = Find { hash, found: None };
    let summary = parsed(bytes, at, &mut find)?;
    Ok(find.found.map(|index| summary.is_reverted(index)))
}

impl Scan {
    /// Nothing read yet; the first block to take is `first`.
    pub(crate) fn starting_at(first: u64) -> Self {
        Self { next: first, ..Self::default() }
    }

    /// An empty scan that goes on where this one ends, to be [`join`](Self::join)ed to it.
    pub(crate) fn onward(&self) -> Self {
        Self { next: self.next, last: self.last, ..Self::default() }
    }

    /// Adds what `part`, begun by [`onward`](Self::onward) of this scan as it still is, has read.
    pub(crate) fn join(&mut self, part: Self) {
        self.next = part.next;
        self.last = part.last;
        self.applied.extend(part.applied);
        self.refused.extend(part.refused);
        self.claimed.extend(part.claimed);
        self.touched.extend(part.touched);
    }

    /// The root of the burn tree the applied burns make: a checkpoint that counts as many burns commits to the same one.
    pub(crate) fn burn_root(&self, config_id: &Hash) -> Hash {
        let mut tree = IncrementalTree::new();
        for (k, n) in self.applied.iter().enumerate() {
            // Full at 2^32 burns, where the vault's own tree is too.
            let _ = tree.append(outbound::burn_leaf(config_id, k as u64, &n.token, &n.amount, &n.c_out, &n.r));
        }
        tree.root()
    }

    /// Takes block `next` from its bytes, or says why not and leaves the scan as it was.
    pub(crate) fn take(&mut self, bytes: &[u8], of: &Of) -> Result<(), Fault> {
        let at = self.next;
        let mut seen = Seen { program: &of.program, calls: Vec::new(), private: Vec::new() };
        let summary = parsed(bytes, at, &mut seen).map_err(Fault::Bad)?;
        if self.last.is_some_and(|last| last != summary.header.prev_block_hash) {
            return Err(Fault::Moved(format!("block {at} names another block before it than the one read there")));
        }
        for (tx, message) in &seen.calls {
            self.call(message, summary.is_reverted(*tx), of);
        }
        for (tx, bytes) in &seen.private {
            if !summary.is_reverted(*tx) {
                self.touched.extend(context_accounts(bytes, &of.program));
            }
        }
        self.next = at + 1;
        self.last = Some(summary.header.hash);
        Ok(())
    }

    fn call(&mut self, message: &[u8], refused: bool, of: &Of) {
        if let Ok(Some(Wire::Burn(b))) = Wire::decode(message) {
            if b.config_id == of.config_id {
                let list = if refused { &mut self.refused } else { &mut self.applied };
                list.push(bw::Note { r: b.r, memo: b.memo, mac: b.mac, token: b.token, amount: b.amount, c_out: b.c_out });
            }
            return;
        }
        // A refused claim spends nothing.
        if refused {
            return;
        }
        let Some(claim) = deployed::decode_claim(message).filter(|c| !c.private && c.config_id == of.config_id) else { return };
        let w = &claim.witness;
        let Some(kind) = DestKind::from_byte(w.kind) else { return };
        let leaf = inbound::deposit_leaf(w.leaf_index, &w.depositor, &w.token, &w.amount, &inbound::commitment(&w.s, kind, &w.dest));
        let id = inbound::deposit_id(&of.chain_id, &of.vault, w.leaf_index, &leaf);
        self.claimed.insert(inbound::nullifier(&w.s, &id));
    }
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;
    use ferrata_lez_bridge_wire::BridgeMessage;

    pub(crate) const PROGRAM: Hash = [0x50; 32];
    pub(crate) const CID: Hash = [0xc1; 32];

    pub(crate) fn of() -> Of {
        let mut chain_id = [0u8; 32];
        chain_id[31] = 5;
        Of { program: PROGRAM, config_id: CID, chain_id, vault: [0x7a; 20] }
    }

    pub(crate) fn note(b: u8) -> bw::Note {
        bw::Note { r: [b; 32], memo: [b; 20], mac: [b; 16], token: [0; 20], amount: [b; 32], c_out: [b; 32] }
    }

    pub(crate) fn burn(config_id: Hash, n: &bw::Note) -> Vec<u8> {
        borsh::to_vec(&BridgeMessage::Burn { config_id, r: n.r, memo: n.memo, mac: n.mac, token: n.token, amount: n.amount, c_out: n.c_out }).unwrap()
    }

    /// Who runs a message in a test transaction.
    #[derive(Clone, Copy, PartialEq)]
    pub(crate) enum By {
        /// The root call of a public transaction.
        Public,
        /// A private actor's message to a public actor.
        Private,
        /// A public actor's message to a private actor: no public actor runs it.
        ToPrivate,
        /// A step of a private transaction's fee fallback, which applies only when the rest fails.
        Fallback,
        /// Nobody here: the message is a whole transaction, as it was sent.
        Sent,
    }

    pub(crate) struct Tx {
        pub by: By,
        pub program: Hash,
        pub messages: Vec<Vec<u8>>,
        /// The accounts its public context names with `program`, ascending.
        pub actors: Vec<Hash>,
        pub refused: bool,
    }

    pub(crate) fn tx(by: By, message: Vec<u8>) -> Tx {
        Tx { by, program: PROGRAM, messages: vec![message], actors: Vec::new(), refused: false }
    }

    pub(crate) fn refused(mut t: Tx) -> Tx {
        t.refused = true;
        t
    }

    fn list(out: &mut Vec<u8>, n: usize) {
        out.extend_from_slice(&(n as u32).to_le_bytes());
    }

    fn message(out: &mut Vec<u8>, m: &[u8]) {
        list(out, m.len());
        out.extend_from_slice(m);
    }

    const V040: bool = cfg!(feature = "lez-040");

    /// `PublicExecutionContext`: the actors, then empty sets (three from v0.4.0, two before).
    fn context(out: &mut Vec<u8>, t: &Tx) {
        list(out, t.actors.len());
        for a in &t.actors {
            out.extend_from_slice(a);
            out.extend_from_slice(&t.program);
            if V040 {
                out.push(0);
            }
        }
        for _ in 0..if V040 { 3 } else { 2 } {
            list(out, 0);
        }
    }

    /// Boundary steps that deliver `messages` to actors of the program (`tag` 0: private to public, 1: public to private).
    fn boundary(out: &mut Vec<u8>, t: &Tx, tag: u8, messages: &[Vec<u8>]) {
        list(out, messages.len());
        for m in messages {
            out.push(tag);
            out.extend_from_slice(&[0xf0; 64]); // from
            out.extend_from_slice(&[0x70; 32]); // to: the account, then the program
            out.extend_from_slice(&t.program);
            message(out, m);
            list(out, 0); // grants, or inherited_authorizations before v0.4.0
            if !V040 {
                out.push(0); // inherits_entry_authorizations
            }
            list(out, 0); // pda_seeds
        }
    }

    pub(crate) fn encode_tx(t: &Tx) -> Vec<u8> {
        if t.by == By::Sent {
            return t.messages[0].clone();
        }
        let mut out = vec![if t.by == By::Public { 0 } else { 1 }];
        context(&mut out, t);
        if t.by == By::Public {
            assert_eq!(t.messages.len(), 1, "a public transaction has one root call");
            out.extend_from_slice(&[0x70; 32]);
            out.extend_from_slice(&t.program);
            message(&mut out, &t.messages[0]);
            if V040 {
                list(&mut out, 0); // nonces
                out.push(0); // no fee declaration
            } else {
                out.push(0);
                list(&mut out, 0);
            }
            list(&mut out, 0); // admission evidence
            list(&mut out, 0); // witnesses
            return out;
        }
        match t.by {
            By::Private => boundary(&mut out, t, 0, &t.messages),
            By::ToPrivate => boundary(&mut out, t, 1, &t.messages),
            _ => boundary(&mut out, t, 0, &[]),
        }
        list(&mut out, 0); // async messages
        list(&mut out, 0); // recovery bindings
        out.push(0); // no public root
        list(&mut out, 0); // private actions
        out.extend_from_slice(&[0; 4]); // no validity bounds
        list(&mut out, 0); // program image claims
        if t.by == By::Fallback {
            out.push(1); // a proven fee
            out.push(0); // no refund account
            if V040 {
                out.extend_from_slice(&[0; 8]); // tip
            }
            out.push(1); // a fallback
            out.extend_from_slice(&[0; 96]); // nullifier, root, commitment
            list(&mut out, 0); // ciphertext
            if !V040 {
                list(&mut out, 0); // epk
            }
            boundary(&mut out, t, 0, &t.messages);
        } else {
            out.push(0);
        }
        list(&mut out, 0); // nonces
        if V040 {
            out.push(0); // no fee declaration
        }
        list(&mut out, 0); // admission evidence
        list(&mut out, 0); // witnesses
        list(&mut out, 0); // proof
        out
    }

    /// A block of this build's LEZ with `txs` (and, from v0.4.0, the fee and clock transactions after them), its hash
    /// computed as LEZ does; `prev`: the hash of the block before it.
    pub(crate) fn encode_block(id: u64, prev: Hash, txs: &[Tx]) -> (Vec<u8>, Hash) {
        let mut out = id.to_le_bytes().to_vec();
        out.extend_from_slice(&prev);
        out.extend_from_slice(&[0; 32]);
        out.extend_from_slice(&(1_700_000_000_000 + id).to_le_bytes());
        let trailing = if V040 { 2 } else { 0 };
        list(&mut out, txs.len() + trailing);
        for t in txs {
            out.extend(encode_tx(t));
        }
        for _ in 0..trailing {
            out.extend(encode_tx(&Tx { program: [0xfe; 32], ..tx(By::Public, vec![0]) }));
        }
        if V040 {
            list(&mut out, txs.len());
            for t in txs {
                out.push(u8::from(!t.refused));
                out.extend_from_slice(&[0; 64]);
            }
        } else {
            let reverted: Vec<u64> = txs.iter().enumerate().filter(|(_, t)| t.refused).map(|(i, _)| i as u64).collect();
            list(&mut out, reverted.len());
            for i in reverted {
                out.extend_from_slice(&i.to_le_bytes());
            }
        }
        out.push(0); // Pending
        let hash = block::hash_parsed_block(&out).unwrap();
        out[40..72].copy_from_slice(&hash);
        (out, hash)
    }

    /// Consecutive blocks from `first`, linked.
    pub(crate) fn chain(first: u64, blocks: &[Vec<Tx>]) -> Vec<Vec<u8>> {
        let mut prev = [0x99; 32];
        let mut out = Vec::new();
        for (i, txs) in blocks.iter().enumerate() {
            let (bytes, hash) = encode_block(first + i as u64, prev, txs);
            prev = hash;
            out.push(bytes);
        }
        out
    }

    /// Blocks 1 to `n`, none with a transaction of a user.
    pub(crate) fn empty_chain(n: usize) -> Vec<Vec<u8>> {
        chain(1, &(0..n).map(|_| Vec::new()).collect::<Vec<_>>())
    }

    /// Each transaction of a block, public or private, is found by the name LEZ gives it, with what the block says of it.
    #[test]
    fn a_block_says_which_of_its_transactions_reverted() {
        let private = |b: u8| Tx { actors: vec![[b; 32]], ..tx(By::Private, burn(CID, &note(b))) };
        let txs = [tx(By::Public, burn(CID, &note(1))), refused(tx(By::Public, burn(CID, &note(2)))), private(3), refused(private(4))];
        let name = |t: &Tx| crate::lezkey::sha256(&[&encode_tx(t)[1..]]);
        let (bytes, _) = encode_block(7, [9; 32], &txs);
        for t in &txs {
            assert_eq!(reverted_in(&bytes, 7, &name(t)), Ok(Some(t.refused)));
        }
        assert_eq!(reverted_in(&bytes, 7, &name(&private(5))), Ok(None), "a transaction the block does not hold");
        assert!(reverted_in(&bytes, 8, &name(&txs[0])).unwrap_err().contains("gave block 7 where block 8 belongs"));
        // The same transactions, each said to have done the opposite, under the block's old hash.
        let (other, _) = encode_block(7, [9; 32], &txs.map(|t| Tx { refused: !t.refused, ..t }));
        let mut forged = other;
        forged[40..72].copy_from_slice(&bytes[40..72]);
        assert!(reverted_in(&forged, 7, &name(&private(3))).unwrap_err().contains("not the hash of its contents"));
    }

    fn read(first: u64, blocks: &[Vec<Tx>]) -> Scan {
        let mut scan = Scan::starting_at(first);
        for b in chain(first, blocks) {
            scan.take(&b, &of()).unwrap();
        }
        scan
    }

    #[test]
    fn burns_keep_the_order_of_their_transactions() {
        // A public burn before a private one in the same block, then the other way round.
        let scan = read(
            7,
            &[
                vec![tx(By::Public, burn(CID, &note(1))), tx(By::Private, burn(CID, &note(2)))],
                vec![tx(By::Private, burn(CID, &note(3))), tx(By::Public, burn(CID, &note(4)))],
            ],
        );
        assert_eq!(scan.applied, vec![note(1), note(2), note(3), note(4)]);
        assert_eq!((scan.next, scan.refused.len()), (9, 0));
    }

    #[test]
    fn a_burn_refused_first_and_applied_later_counts_where_it_was_applied() {
        // The same note refused in one block and applied two blocks later, another burn between them.
        let scan = read(
            1,
            &[
                vec![refused(tx(By::Public, burn(CID, &note(1))))],
                vec![tx(By::Public, burn(CID, &note(2)))],
                vec![tx(By::Public, burn(CID, &note(1)))],
            ],
        );
        assert_eq!(scan.applied, vec![note(2), note(1)]);
        assert_eq!(scan.refused, vec![note(1)]);
    }

    #[test]
    fn only_what_a_public_actor_of_this_bridge_runs_under_this_configuration_counts() {
        let other_program = Tx { program: [0x51; 32], ..tx(By::Public, burn(CID, &note(1))) };
        let mut trailing = burn(CID, &note(5));
        trailing.push(0);
        let scan = read(
            1,
            &[vec![
                other_program,
                tx(By::Public, burn([0xc2; 32], &note(2))),
                tx(By::ToPrivate, burn(CID, &note(3))),
                tx(By::Fallback, burn(CID, &note(4))),
                tx(By::Public, trailing),
                // Two burns delivered in one private transaction keep their order.
                Tx { messages: vec![burn(CID, &note(6)), burn(CID, &note(7))], ..tx(By::Private, Vec::new()) },
            ]],
        );
        assert_eq!(scan.applied, vec![note(6), note(7)]);
        assert!(scan.refused.is_empty());
    }

    #[test]
    fn the_list_gives_the_root_the_checkpoint_program_commits() {
        let blocks = [
            vec![tx(By::Public, burn(CID, &note(1))), refused(tx(By::Private, burn(CID, &note(2))))],
            vec![],
            vec![tx(By::Private, burn(CID, &note(3))), tx(By::Public, burn(CID, &note(2)))],
        ];
        let scan = read(1, &blocks);
        // The checkpoint's own tree over the leaves its rule makes.
        let zeros = checkpoint_core::tree::zero_hashes();
        let mut theirs = checkpoint_core::tree::Frontier::default();
        for (k, n) in [note(1), note(3), note(2)].iter().enumerate() {
            theirs.append(checkpoint_core::tree::burn_leaf(&CID, k as u64, &n.token, &n.amount, &n.c_out, &n.r)).unwrap();
        }
        assert_eq!(scan.burn_root(&CID), theirs.root(&zeros));
        assert_eq!(Scan::starting_at(1).burn_root(&CID), checkpoint_core::tree::Frontier::default().root(&zeros), "no burn yet");
    }

    #[test]
    fn a_block_that_does_not_belong_is_not_taken() {
        let blocks = chain(4, &[vec![tx(By::Public, burn(CID, &note(1)))], vec![tx(By::Public, burn(CID, &note(2)))], vec![]]);
        let mut scan = Scan::starting_at(4);
        scan.take(&blocks[0], &of()).unwrap();
        let unchanged = |scan: &Scan| assert_eq!((scan.next, &scan.applied), (5, &vec![note(1)]));

        // A gap, and the same block again.
        for b in [&blocks[2], &blocks[0]] {
            assert!(matches!(scan.take(b, &of()), Err(Fault::Bad(why)) if why.contains("where block 5 belongs")));
            unchanged(&scan);
        }
        // Contents changed under the old hash: the burn's amount.
        let mut changed = blocks[1].clone();
        let at = changed.windows(32).position(|w| w == [2u8; 32]).unwrap();
        changed[at] ^= 1;
        assert!(matches!(scan.take(&changed, &of()), Err(Fault::Bad(why)) if why.contains("not the hash of its contents")));
        unchanged(&scan);
        // Another chain's block 5: well-formed, but it follows another block 4.
        let (other, _) = encode_block(5, [0x11; 32], &[tx(By::Public, burn(CID, &note(9)))]);
        assert!(matches!(scan.take(&other, &of()), Err(Fault::Moved(_))));
        unchanged(&scan);
        // Cut short, and with a byte too many.
        for bad in [&blocks[1][..blocks[1].len() - 1], &[&blocks[1][..], &[0]].concat()] {
            assert!(matches!(scan.take(bad, &of()), Err(Fault::Bad(_))));
            unchanged(&scan);
        }
        scan.take(&blocks[1], &of()).unwrap();
        assert_eq!(scan.applied, vec![note(1), note(2)]);
    }

    #[test]
    fn a_scan_read_in_parts_is_the_scan_read_at_once() {
        let blocks: Vec<Vec<Tx>> = (1..=6u8)
            .map(|b| vec![Tx { actors: vec![[b; 32]], ..tx(By::Private, burn(CID, &note(b))) }, refused(tx(By::Public, burn(CID, &note(b + 100))))])
            .collect();
        let whole = read(3, &blocks);
        let mut scan = Scan::starting_at(3);
        for part in chain(3, &blocks).chunks(4) {
            let mut p = scan.onward();
            for b in part {
                p.take(b, &of()).unwrap();
            }
            scan.join(p);
        }
        assert_eq!((scan.next, scan.last, &scan.applied, &scan.refused), (whole.next, whole.last, &whole.applied, &whole.refused));
        assert_eq!((&scan.touched, scan.touched.len()), (&whole.touched, 6));
    }

    #[test]
    fn claims_are_found_from_the_blocks_alone() {
        let of = of();
        let witness = |b: u8, kind: u8| bw::ClaimWitness {
            depositor: [b; 20],
            token: [0; 20],
            amount: [b; 32],
            leaf_index: u64::from(b),
            path: vec![[0; 32]; 32],
            s: [b; 32],
            kind,
            dest: [b; 32],
        };
        let claim = |config_id: Hash, b: u8| {
            borsh::to_vec(&BridgeMessage::Claim { config_id, leaf_count: 9, witness: witness(b, 2), relayer: None }).unwrap()
        };
        let nullifier = |b: u8| {
            let w = witness(b, 2);
            let c = inbound::commitment(&w.s, DestKind::Public, &w.dest);
            let leaf = inbound::deposit_leaf(w.leaf_index, &w.depositor, &w.token, &w.amount, &c);
            inbound::nullifier(&w.s, &inbound::deposit_id(&of.chain_id, &of.vault, w.leaf_index, &leaf))
        };
        // A private transaction names its accounts with the bridge program, and one with another program.
        let mut other = Tx { program: [0x51; 32], actors: vec![[0x0b; 32]], ..tx(By::Private, vec![9]) };
        other.messages.clear();
        let private = |a: u8| Tx { actors: vec![[a; 32], [a + 1; 32]], messages: Vec::new(), ..tx(By::Private, Vec::new()) };
        let scan = read(
            1,
            &[vec![
                tx(By::Public, claim(CID, 1)),
                refused(tx(By::Public, claim(CID, 2))),
                tx(By::Public, claim([0xc2; 32], 3)),
                private(0x20),
                refused(private(0x30)),
                other,
                // A public transaction's accounts are not a private claim's.
                Tx { actors: vec![[0x40; 32]], ..tx(By::Public, vec![9]) },
            ]],
        );
        assert_eq!(scan.claimed, HashSet::from([nullifier(1)]));
        assert_eq!(scan.touched, HashSet::from([[0x20; 32], [0x21; 32]]));
        assert!(scan.applied.is_empty() && scan.refused.is_empty());
    }
}
