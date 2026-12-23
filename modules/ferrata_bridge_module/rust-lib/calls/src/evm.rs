//! The vault, read through Logos Core's own `eth_rpc_module` (or, natively and as the fallback, a plain `http://`
//! endpoint): the module's Ethereum reads without the chain service (`session.rs`) and without the `ferrata` tool's
//! alloy client. The reads are those of `cli/src/eth.rs` (`deposit_price`, `deposit_list`, `accepted_roots`,
//! `released_nullifiers`, `refunded_leaves`) and of `seqnet-chain`'s `registry` and `info`, made here with the ABI
//! encoded by hand (the module crate keeps its few dependencies; its `Cargo.lock` is what the builder builds).
//!
//! Nothing read here is trusted for a proof: a claim's root is the one LEZ imported under an attested record, a
//! release's burn root is checked by the vault. The deposit list is checked as `eth.rs` checks it: `nextLeafIndex`
//! deposits, leaf indices 0, 1, 2 ..., and the root of their leaves equal to `depositRoot` at the same block.

use std::collections::HashMap;

use ferrata_bridge_core::{
    inbound,
    tree::IncrementalTree,
    Address, Hash, U256,
};
use serde_json::{json, Value};

use crate::rpc::Rpc;
use crate::{hex, unhex};

/// Keccak-256.
pub(crate) fn keccak(data: &[u8]) -> [u8; 32] {
    use tiny_keccak::{Hasher, Keccak};
    let mut k = Keccak::v256();
    k.update(data);
    let mut out = [0u8; 32];
    k.finalize(&mut out);
    out
}

/// An address in EIP-55 mixed case (what `tx_sender_module` and the signer manager key accounts by when they print them).
pub(crate) fn checksum(a: &Address) -> String {
    let lower: String = a.iter().map(|b| format!("{b:02x}")).collect();
    let h = keccak(lower.as_bytes());
    let mut out = String::from("0x");
    for (i, c) in lower.chars().enumerate() {
        let nibble = (h[i / 2] >> if i % 2 == 0 { 4 } else { 0 }) & 0xf;
        out.push(if c.is_ascii_alphabetic() && nibble >= 8 { c.to_ascii_uppercase() } else { c });
    }
    out
}

/// A function's selector: the first four bytes of the Keccak-256 of its signature.
pub(crate) fn selector(signature: &str) -> [u8; 4] {
    let h = keccak(signature.as_bytes());
    [h[0], h[1], h[2], h[3]]
}

/// One ABI value, as the encoder needs it: a word (every static elementary type), a dynamic array, dynamic
/// bytes, or a tuple (static or dynamic by its members; a fixed-size array `T[k]` is a tuple of k).
#[derive(Clone, Debug, PartialEq, Eq)]
pub(crate) enum Abi {
    W([u8; 32]),
    Arr(Vec<Abi>),
    Bytes(Vec<u8>),
    Tup(Vec<Abi>),
}

impl Abi {
    pub(crate) fn addr(a: &Address) -> Abi {
        let mut w = [0u8; 32];
        w[12..].copy_from_slice(a);
        Abi::W(w)
    }
    pub(crate) fn uint(n: u128) -> Abi {
        let mut w = [0u8; 32];
        w[16..].copy_from_slice(&n.to_be_bytes());
        Abi::W(w)
    }
    pub(crate) fn boolean(b: bool) -> Abi {
        Abi::uint(u128::from(b))
    }
    fn dynamic(&self) -> bool {
        match self {
            Abi::W(_) => false,
            Abi::Arr(_) | Abi::Bytes(_) => true,
            Abi::Tup(v) => v.iter().any(Abi::dynamic),
        }
    }
    fn head_size(&self) -> usize {
        match self {
            Abi::Tup(v) if !self.dynamic() => v.iter().map(Abi::head_size).sum(),
            _ => 32,
        }
    }
    /// The value's own encoding (what goes in a tail, or inline when static).
    fn encode(&self) -> Vec<u8> {
        match self {
            Abi::W(w) => w.to_vec(),
            Abi::Tup(v) => encode_seq(v),
            Abi::Arr(v) => {
                let mut out = Abi::uint(v.len() as u128).encode();
                out.extend(encode_seq(v));
                out
            }
            Abi::Bytes(b) => {
                let mut out = Abi::uint(b.len() as u128).encode();
                out.extend_from_slice(b);
                out.resize(32 + b.len().div_ceil(32) * 32, 0);
                out
            }
        }
    }
}

/// The ABI's head-and-tail encoding of a sequence (a call's arguments, a tuple's members, an array's elements).
pub(crate) fn encode_seq(items: &[Abi]) -> Vec<u8> {
    let head_len: usize = items.iter().map(Abi::head_size).sum();
    let (mut head, mut tail) = (Vec::with_capacity(head_len), Vec::new());
    for item in items {
        if item.dynamic() {
            head.extend(Abi::uint((head_len + tail.len()) as u128).encode());
            tail.extend(item.encode());
        } else {
            head.extend(item.encode());
        }
    }
    head.extend(tail);
    head
}

/// A call's data: the signature's selector and its arguments.
pub(crate) fn calldata(signature: &str, args: &[Abi]) -> Vec<u8> {
    let mut out = selector(signature).to_vec();
    out.extend(encode_seq(args));
    out
}

/// The 32-byte word `i` of ABI-encoded data.
pub(crate) fn word(data: &[u8], i: usize) -> Result<[u8; 32], String> {
    data.get(i * 32..i * 32 + 32)
        .map(|w| w.try_into().expect("32 bytes"))
        .ok_or_else(|| format!("the ABI data has no word {i} ({} bytes)", data.len()))
}

pub(crate) fn as_u64(w: &[u8; 32]) -> Result<u64, String> {
    if w[..24].iter().any(|b| *b != 0) {
        return Err(format!("{} does not fit in 64 bits", hex(w)));
    }
    Ok(u64::from_be_bytes(w[24..].try_into().expect("8 bytes")))
}

pub(crate) fn as_u128(w: &[u8; 32]) -> Result<u128, String> {
    if w[..16].iter().any(|b| *b != 0) {
        return Err(format!("{} does not fit in 128 bits", hex(w)));
    }
    Ok(u128::from_be_bytes(w[16..].try_into().expect("16 bytes")))
}

pub(crate) fn as_address(w: &[u8; 32]) -> Address {
    w[12..].try_into().expect("20 bytes")
}

/// A 256-bit big-endian number in decimal (amounts are shown and sent to `tx_sender_module` as decimal wei).
pub(crate) fn dec(w: &[u8; 32]) -> String {
    let mut n = *w;
    let mut digits = Vec::new();
    loop {
        // n = n / 10, the remainder is the next digit.
        let mut rem = 0u32;
        for byte in n.iter_mut() {
            let cur = (rem << 8) | u32::from(*byte);
            *byte = (cur / 10) as u8;
            rem = cur % 10;
        }
        digits.push(b'0' + rem as u8);
        if n.iter().all(|b| *b == 0) {
            break;
        }
    }
    digits.reverse();
    String::from_utf8(digits).expect("ASCII digits")
}

/// A decimal amount as hex digits without leading zeros (`0` for zero), as JSON-RPC quantities are written.
pub(crate) fn dec_to_hex(decimal: &str) -> Result<String, String> {
    let w = crate::u256(&json!(decimal), "an amount")?;
    let h: String = w.iter().map(|b| format!("{b:02x}")).collect();
    let t = h.trim_start_matches('0');
    Ok(if t.is_empty() { "0".to_string() } else { t.to_string() })
}

/// The dynamic `uint256[]` whose offset is head word `i` of `data`.
fn word_array(data: &[u8], i: usize) -> Result<Vec<[u8; 32]>, String> {
    let offset = as_u64(&word(data, i)?)? as usize;
    if offset % 32 != 0 {
        return Err(format!("an array offset {offset} that is not a whole word"));
    }
    let base = offset / 32;
    let n = as_u64(&word(data, base)?)? as usize;
    (0..n).map(|k| word(data, base + 1 + k)).collect()
}

/// A hex word or quantity (`0x1`, `0x0a…`: JSON-RPC quantities have no leading zeros), right-aligned in 32 bytes.
fn hex32(v: &Value, what: &str) -> Result<[u8; 32], String> {
    let text = v.as_str().ok_or_else(|| format!("{what}: a hex string"))?;
    let digits = text.strip_prefix("0x").or_else(|| text.strip_prefix("0X")).unwrap_or(text);
    let even = if digits.len() % 2 == 1 { format!("0{digits}") } else { digits.to_string() };
    let b = unhex(&even).map_err(|e| format!("{what}: {e}"))?;
    let mut w = [0u8; 32];
    if b.len() > 32 {
        return Err(format!("{what}: more than 32 bytes"));
    }
    w[32 - b.len()..].copy_from_slice(&b);
    Ok(w)
}

fn quantity(n: u64) -> String {
    format!("0x{n:x}")
}

fn parse_quantity(v: &Value, what: &str) -> Result<u64, String> {
    as_u64(&hex32(v, what)?)
}

/// The vault's `Deposit`, `Release`, `Refund` and `CheckpointFinalized` events (`vault/src/FerrataVault.sol`).
pub(crate) const EV_DEPOSIT: &str = "Deposit(address,uint64,uint64,address,uint256,bytes32)";
pub(crate) const EV_RELEASE: &str = "Release(bytes32,address,address,uint256,address,uint256,bytes32)";
pub(crate) const EV_REFUND: &str = "Refund(uint64,address,address,uint256)";
pub(crate) const EV_TOKEN_REGISTERED: &str = "TokenRegistered(address,uint256[],uint256[],uint256,uint256)";
pub(crate) const EV_FINALIZED: &str =
    "CheckpointFinalized(uint256,bytes32,bytes32,bytes32,uint64,uint64,bool,uint64,bytes32,uint32,uint32)";
/// The events this module lists: one request asks for all of them.
const EVENTS: [&str; 5] = [EV_DEPOSIT, EV_RELEASE, EV_REFUND, EV_TOKEN_REGISTERED, EV_FINALIZED];

/// A deposit as the vault's `Deposit` event tells it, with its block.
#[derive(Clone, Debug, PartialEq, Eq)]
pub(crate) struct DepositEvent {
    pub depositor: Address,
    pub j: u64,
    pub leaf_index: u64,
    pub token: Address,
    pub amount: U256,
    pub commitment: Hash,
    pub block: u64,
}

/// Decodes one log of the vault as a `Deposit` (`None` when it is another event).
pub(crate) fn deposit_of_log(log: &Value) -> Result<Option<DepositEvent>, String> {
    let topics: Vec<[u8; 32]> =
        log["topics"].as_array().into_iter().flatten().map(|t| hex32(t, "topic")).collect::<Result<_, _>>()?;
    if topics.first() != Some(&keccak(EV_DEPOSIT.as_bytes())) {
        return Ok(None);
    }
    if topics.len() != 3 {
        return Err("a Deposit log without its two indexed topics".into());
    }
    let data = unhex(log["data"].as_str().unwrap_or("0x")).map_err(|e| format!("a Deposit log's data: {e}"))?;
    Ok(Some(DepositEvent {
        depositor: as_address(&topics[1]),
        token: as_address(&topics[2]),
        j: as_u64(&word(&data, 0)?)?,
        leaf_index: as_u64(&word(&data, 1)?)?,
        amount: word(&data, 2)?,
        commitment: word(&data, 3)?,
        block: log["blockNumber"].as_str().map_or(Ok(0), |_| parse_quantity(&log["blockNumber"], "blockNumber"))?,
    }))
}

/// A burn root the vault accepts (`eth.rs`'s `AcceptedRoot`).
#[derive(Clone, Debug, PartialEq, Eq)]
pub(crate) struct AcceptedRoot {
    pub root: Hash,
    pub count: u64,
    pub index: u64,
    pub finalized_at: u64,
}

/// Multicall3, at this one address on Ethereum, Sepolia and most other chains: many views answered by one `eth_call`, all
/// at one block.
const MULTICALL3: Address = [0xca, 0x11, 0xbd, 0xe0, 0x59, 0x77, 0xb3, 0x63, 0x11, 0x67, 0x02, 0x88, 0x62, 0xbe, 0x2a, 0x17, 0x39, 0x76, 0xca, 0x11];
/// The most views in one request.
const TOGETHER: usize = 200;

/// What Multicall3's `aggregate3` answered for each of `n` calls: its data, or `None` where that call failed. `None` for the
/// whole: no such answer (a chain without Multicall3 answers with nothing), or one that gives the same bytes for several
/// calls (which could make a small answer fill the memory).
fn aggregated(data: &[u8], n: usize) -> Option<Vec<Option<&[u8]>>> {
    let uint = |at: usize| -> Option<usize> { as_u64(data.get(at..at.checked_add(32)?)?.try_into().ok()?).ok()?.try_into().ok() };
    let list = uint(0)?;
    let first = list.checked_add(32)?;
    if uint(list)? != n {
        return None;
    }
    let answers = (0..n)
        .map(|k| {
            let item = first.checked_add(uint(first.checked_add(k.checked_mul(32)?)?)?)?;
            let bytes = item.checked_add(uint(item.checked_add(32)?)?)?;
            let start = bytes.checked_add(32)?;
            let answer = data.get(start..start.checked_add(uint(bytes)?)?)?;
            Some((uint(item)? == 1).then_some(answer))
        })
        .collect::<Option<Vec<_>>>()?;
    (answers.iter().flatten().map(|a| a.len()).sum::<usize>() <= data.len()).then_some(answers)
}

/// The vault as one Ethereum path sees it.
pub(crate) struct Vault {
    pub rpc: Rpc,
    pub vault: Address,
    pub chunk: u64,
    /// The vault's logs of [`EVENTS`] before block `next`: what a session has read already ([`Vault::knowing`]), and all
    /// of them once a list was asked for.
    logs: Vec<Value>,
    next: u64,
    /// The block the lists go to: the newest when the first of them was asked for.
    newest: Option<u64>,
    /// Answers read together and not used yet ([`Vault::together`]), by contract and calldata.
    ahead: HashMap<(Address, Vec<u8>), Vec<u8>>,
}

impl Vault {
    /// `eth`: `{"via": "eth_rpc_module", "chain_id": N}` (Logos Core) or `{"via": "http", "rpc_url": URL}`.
    pub fn new(eth: &Value, vault: Address, from_block: u64) -> Result<Self, String> {
        let rpc = Rpc::from_request(&json!({ "eth": eth }), 30_000)?;
        Ok(Self { rpc, vault, chunk: 10_000, logs: Vec::new(), next: from_block, newest: None, ahead: HashMap::new() })
    }

    /// This vault, its lists going on to block `newest` from `logs`, all of them before block `next`.
    pub fn knowing(self, logs: Vec<Value>, next: u64, newest: u64) -> Self {
        Self { logs, next, newest: Some(newest), ..self }
    }

    /// `eth_call` of `to` at `block` (`None`: latest); the returned data.
    pub fn call_at(&mut self, to: &Address, data: &[u8], block: Option<u64>) -> Result<Vec<u8>, String> {
        if block.is_none() {
            if let Some(answer) = self.ahead.remove(&(*to, data.to_vec())) {
                return Ok(answer);
            }
        }
        let tag = block.map_or_else(|| json!("latest"), |b| json!(quantity(b)));
        let r = self.rpc.call("eth_call", json!([{ "to": hex(to), "data": hex(data) }, tag]))?;
        unhex(r.as_str().ok_or("eth_call: no data")?).map_err(|e| format!("eth_call: {e}"))
    }

    /// `read`, with `views` (a contract and its calldata) read at the latest block in one request first, through
    /// Multicall3: a call of `read` that asks for one of them gets that answer, once. A registry takes some twenty views a
    /// token, and a public RPC is asked at most twice a second (net.rs `pace`). Where the chain has no Multicall3, or a view
    /// fails in it, `read` asks for it by itself, and says what is wrong.
    fn together<T>(&mut self, views: Vec<(Address, Vec<u8>)>, read: impl FnOnce(&mut Self) -> Result<T, String>) -> Result<T, String> {
        for part in views.chunks(TOGETHER).filter(|p| p.len() > 1) {
            let calls = part.iter().map(|(to, data)| Abi::Tup(vec![Abi::addr(to), Abi::boolean(true), Abi::Bytes(data.clone())])).collect();
            let answer = self.call_at(&MULTICALL3, &calldata("aggregate3((address,bool,bytes)[])", &[Abi::Arr(calls)]), None).unwrap_or_default();
            for (view, answer) in part.iter().zip(aggregated(&answer, part.len()).unwrap_or_default()) {
                if let Some(answer) = answer {
                    self.ahead.insert(view.clone(), answer.to_vec());
                }
            }
        }
        let out = read(self);
        for view in &views {
            self.ahead.remove(view); // not asked for: no later call gets it, when the chain has moved on
        }
        out
    }

    /// [`Vault::together`] for views of the vault itself.
    fn views_together<T>(&mut self, views: impl IntoIterator<Item = Vec<u8>>, read: impl FnOnce(&mut Self) -> Result<T, String>) -> Result<T, String> {
        let vault = self.vault;
        self.together(views.into_iter().map(|data| (vault, data)).collect(), read)
    }

    /// A view of the vault.
    pub fn view(&mut self, signature: &str, args: &[Abi], block: Option<u64>) -> Result<Vec<u8>, String> {
        let vault = self.vault;
        self.call_at(&vault, &calldata(signature, args), block).map_err(|e| format!("{signature}: {e}"))
    }

    fn view_word(&mut self, signature: &str, args: &[Abi], i: usize) -> Result<[u8; 32], String> {
        let data = self.view(signature, args, None)?;
        word(&data, i)
    }

    pub fn block_number(&mut self) -> Result<u64, String> {
        parse_quantity(&self.rpc.call("eth_blockNumber", json!([]))?, "eth_blockNumber")
    }

    /// Block `n`'s hash; `None`: the RPC has no such block.
    pub fn block_hash(&mut self, n: u64) -> Result<Option<String>, String> {
        Ok(self.rpc.call("eth_getBlockByNumber", json!([quantity(n), false]))?["hash"].as_str().map(str::to_lowercase))
    }

    /// The latest block's time (Ethereum time, seconds).
    pub fn now(&mut self) -> Result<u64, String> {
        let b = self.rpc.call("eth_getBlockByNumber", json!(["latest", false]))?;
        parse_quantity(&b["timestamp"], "the latest block's timestamp")
    }

    pub fn balance(&mut self, who: &Address) -> Result<U256, String> {
        hex32(&self.rpc.call("eth_getBalance", json!([hex(who), "latest"]))?, "eth_getBalance")
    }

    /// What `who`'s balance grew by in block `block`: what a release there paid it. Not what it holds more than before the
    /// release was asked for: its job may have been with the relayer already, and sent meanwhile.
    pub fn paid_in(&mut self, who: &Address, block: u64) -> Result<u128, String> {
        let mut at = |n: u64| as_u128(&hex32(&self.rpc.call("eth_getBalance", json!([hex(who), quantity(n)]))?, "eth_getBalance")?);
        Ok(at(block)?.saturating_sub(at(block.saturating_sub(1))?))
    }

    pub fn chain_id(&mut self) -> Result<u64, String> {
        parse_quantity(&self.rpc.call("eth_chainId", json!([]))?, "eth_chainId")
    }

    /// `tokenConfig(token)`: registered, deposits enabled, LEZ unit, unit weight, denominations.
    pub fn token_config(&mut self, token: &Address) -> Result<(bool, bool, U256, U256, Vec<U256>), String> {
        let d = self.view("tokenConfig(address)", &[Abi::addr(token)], None)?;
        Ok((word(&d, 0)?[31] == 1, word(&d, 1)?[31] == 1, word(&d, 2)?, word(&d, 3)?, word_array(&d, 4)?))
    }

    /// `feeState(token)`: the schedule in force and when the announced one takes effect (0: none).
    pub fn fee_state(&mut self, token: &Address) -> Result<(u64, u64), String> {
        let d = self.view("feeState(address)", &[Abi::addr(token)], None)?;
        Ok((as_u64(&word(&d, 0)?)?, as_u64(&word(&d, 1)?)?))
    }

    /// `fees(token, index, denomIndex)`: mint, relay, burn and checkpoint fee.
    pub fn fees(&mut self, token: &Address, index: u64, d: u8) -> Result<[U256; 4], String> {
        let data = self.view(
            "fees(address,uint256,uint8)",
            &[Abi::addr(token), Abi::uint(u128::from(index)), Abi::uint(u128::from(d))],
            None,
        )?;
        Ok([word(&data, 0)?, word(&data, 1)?, word(&data, 2)?, word(&data, 3)?])
    }

    /// `tokenCap(token, direction)` or, without a token, `globalCap(direction)`: capacity, refill, available.
    pub fn cap(&mut self, token: Option<&Address>, direction: u8) -> Result<Value, String> {
        let d = match token {
            Some(t) => self.view("tokenCap(address,uint8)", &[Abi::addr(t), Abi::uint(u128::from(direction))], None)?,
            None => self.view("globalCap(uint8)", &[Abi::uint(u128::from(direction))], None)?,
        };
        Ok(json!({ "capacity": dec(&word(&d, 0)?), "refill_per_second": dec(&word(&d, 1)?), "available": dec(&word(&d, 2)?) }))
    }

    pub fn deposit_count(&mut self, depositor: &Address) -> Result<u64, String> {
        as_u64(&self.view_word("depositCount(address)", &[Abi::addr(depositor)], 0)?)
    }

    pub fn next_leaf_index(&mut self, block: Option<u64>) -> Result<u64, String> {
        as_u64(&word(&self.view("nextLeafIndex()", &[], block)?, 0)?)
    }

    pub fn release_delay_for(&mut self, token: &Address, checkpoint_index: u64) -> Result<u64, String> {
        let w = self.view_word(
            "releaseDelayFor(address,uint256)",
            &[Abi::addr(token), Abi::uint(u128::from(checkpoint_index))],
            0,
        )?;
        Ok(as_u64(&w).unwrap_or(u64::MAX))
    }

    pub fn nullifier_used(&mut self, nullifier: &Hash) -> Result<bool, String> {
        Ok(self.view_word("nullifierUsed(bytes32)", &[Abi::W(*nullifier)], 0)?[31] == 1)
    }

    /// A word-sized public getter without arguments (`admin()`, `retired()`, `depositsFrozenUntil()` ...).
    pub fn getter(&mut self, name: &str) -> Result<[u8; 32], String> {
        self.view_word(&format!("{name}()"), &[], 0)
    }

    /// What a deposit of denomination `d` of `token` costs now (`eth.rs`'s `deposit_price`): the denomination, the
    /// mint and relay fees of the schedule in force (an announced one in force once its time has come).
    pub fn price(&mut self, token: &Address, d: u8) -> Result<Value, String> {
        let (registered, _, _, _, denominations) = self.token_config(token)?;
        if !registered {
            return Err("refused: vault error TokenNotRegistered() (checked before sending)".into());
        }
        let denomination = *denominations
            .get(usize::from(d))
            .ok_or("refused: vault error InvalidDenominationIndex() (checked before sending)")?;
        let (current, pending_at) = self.fee_state(token)?;
        let now = self.now()?;
        let schedule = if pending_at != 0 && now >= pending_at { current + 1 } else { current };
        let f = self.fees(token, schedule, d)?;
        let (den, mint, relay) = (as_u128(&denomination)?, as_u128(&f[0])?, as_u128(&f[1])?);
        Ok(json!({ "denomination": den.to_string(), "mint_fee": mint.to_string(), "relay_fee": relay.to_string(),
                   "total": (den + mint + relay).to_string(), "schedule": schedule }))
    }

    /// The vault's side of the registry for `token` (as `seqnet-chain`'s `registry`).
    pub fn registry(&mut self, token: &Address) -> Result<Value, String> {
        let (mut tokens, vault) = self.registries(&[*token])?;
        Ok(json!({ "token": tokens.remove(0), "vault": vault }))
    }

    /// The vault's side of the registry for each of `tokens`, in their order, with the token's symbol and decimals, and what
    /// holds for the whole vault: two requests, whatever the number of tokens, where the chain has Multicall3.
    pub fn registries(&mut self, tokens: &[Address]) -> Result<(Vec<Value>, Value), String> {
        let vault = self.vault;
        let mut views = Vec::new();
        for t in tokens {
            let of = |signature: &str, more: &[u128]| {
                let args: Vec<Abi> = std::iter::once(Abi::addr(t)).chain(more.iter().map(|n| Abi::uint(*n))).collect();
                (vault, calldata(signature, &args))
            };
            views.extend([
                of("tokenConfig(address)", &[]),
                of("feeState(address)", &[]),
                of("escrowed(address)", &[]),
                of("tokenDepositsFrozenUntil(address)", &[]),
                of("tokenReleasesFrozenUntil(address)", &[]),
                of("tokenCap(address,uint8)", &[0]),
                of("tokenCap(address,uint8)", &[1]),
                of("releaseDelayFor(address,uint256)", &[u128::from(u64::MAX)]),
            ]);
            if *t != [0u8; 20] {
                views.extend(["decimals()", "symbol()"].map(|s| (*t, calldata(s, &[]))));
            }
        }
        for getter in ["depositsFrozenUntil()", "releasesFrozenUntil()", "checkpointsFrozenUntil()", "retired()", "nextLeafIndex()", "checkpointCount()"] {
            views.push((vault, calldata(getter, &[])));
        }
        views.extend([0, 1].map(|direction| (vault, calldata("globalCap(uint8)", &[Abi::uint(direction)]))));
        self.together(views, |v| {
            let mut fees = Vec::new();
            let mut list = Vec::new();
            for t in tokens {
                let (config, schedule) = (v.token_config(t)?, v.fee_state(t)?);
                fees.extend((0..config.4.len()).map(|d| calldata("fees(address,uint256,uint8)", &[Abi::addr(t), Abi::uint(u128::from(schedule.0)), Abi::uint(d as u128)])));
                list.push(v.registry_entry(t, config, schedule)?);
            }
            // The fees last: which there are, the answers above say.
            v.views_together(fees, |v| {
                for (t, entry) in tokens.iter().zip(&mut list) {
                    let schedule = entry["fee_schedule"].as_u64().unwrap_or(0);
                    for (d, denomination) in entry["denominations"].as_array_mut().into_iter().flatten().enumerate() {
                        for (name, fee) in ["mint_fee", "relay_fee", "burn_fee", "checkpoint_fee"].iter().zip(v.fees(t, schedule, d as u8)?) {
                            denomination[*name] = json!(dec(&fee));
                        }
                    }
                }
                Ok(())
            })?;
            let whole = json!({
                "deposits_frozen_until": dec(&v.getter("depositsFrozenUntil")?),
                "releases_frozen_until": dec(&v.getter("releasesFrozenUntil")?),
                "checkpoints_frozen_until": dec(&v.getter("checkpointsFrozenUntil")?),
                "retired": v.getter("retired")?[31] == 1,
                "deposits": v.next_leaf_index(None)?,
                "checkpoints": dec(&v.getter("checkpointCount")?),
                "global_deposit_cap": v.cap(None, 0)?,
                "global_release_cap": v.cap(None, 1)?,
            });
            Ok((list, whole))
        })
    }

    /// A token's entry in the registry, its fees left out.
    fn registry_entry(&mut self, token: &Address, config: (bool, bool, U256, U256, Vec<U256>), schedule: (u64, u64)) -> Result<Value, String> {
        let (registered, deposits_enabled, lez_unit, unit_weight, denominations) = config;
        let (symbol, decimals) = if *token == [0u8; 20] { ("ETH".to_string(), 18) } else { self.erc20_meta(token) };
        let escrowed = self.view_word("escrowed(address)", &[Abi::addr(token)], 0)?;
        let token_deposits_frozen = self.view_word("tokenDepositsFrozenUntil(address)", &[Abi::addr(token)], 0)?;
        let token_releases_frozen = self.view_word("tokenReleasesFrozenUntil(address)", &[Abi::addr(token)], 0)?;
        Ok(json!({
            "token": hex(token),
            "symbol": symbol,
            "decimals": decimals,
            "registered": registered,
            "deposits_enabled": deposits_enabled,
            "lez_unit": dec(&lez_unit),
            "unit_weight": dec(&unit_weight),
            "fee_schedule": schedule.0,
            "fee_schedule_pending_at": schedule.1,
            "denominations": denominations.iter().enumerate().map(|(d, amount)| json!({ "index": d, "amount": dec(amount) })).collect::<Vec<_>>(),
            "escrowed": dec(&escrowed),
            "vault_deposit_cap": self.cap(Some(token), 0)?,
            "vault_release_cap": self.cap(Some(token), 1)?,
            "deposits_frozen_until": dec(&token_deposits_frozen),
            "releases_frozen_until": dec(&token_releases_frozen),
            // The delay a release under the next checkpoints waits (a change by setReleaseDelay applies to those).
            "release_delay_next": if registered { json!(self.release_delay_for(token, u64::MAX)?) } else { Value::Null },
        }))
    }

    /// Every token the vault registered, ETH first: the `TokenRegistered` logs from `from_block`, and ETH when its
    /// entry is registered (whatever block registered it).
    pub fn registered_tokens(&mut self) -> Result<Vec<Address>, String> {
        let mut out: Vec<Address> = Vec::new();
        if self.token_config(&[0u8; 20])?.0 {
            out.push([0u8; 20]);
        }
        for log in self.list(EV_TOKEN_REGISTERED)? {
            let t = as_address(&hex32(&log["topics"][1], "TokenRegistered's token")?);
            if !out.contains(&t) {
                out.push(t);
            }
        }
        Ok(out)
    }

    /// An ERC-20's `symbol()` and `decimals()` (`eth_call`), or a short address and 18 when it does not answer them.
    fn erc20_meta(&mut self, token: &Address) -> (String, u8) {
        let short = format!("{}…", &hex(token)[..8]);
        let decimals = self.call_at(token, &calldata("decimals()", &[]), None).ok()
            .and_then(|d| word(&d, 0).ok()).and_then(|w| as_u64(&w).ok()).and_then(|d| u8::try_from(d).ok()).unwrap_or(18);
        let symbol = self.call_at(token, &calldata("symbol()", &[]), None).ok().and_then(|d| {
            // An ABI string: offset, length, bytes.
            let len = as_u64(&word(&d, 1).ok()?).ok()? as usize;
            let bytes = d.get(64..64 + len)?;
            std::str::from_utf8(bytes).ok().filter(|t| !t.is_empty() && t.len() <= 32).map(str::to_string)
        });
        (symbol.unwrap_or(short), decimals)
    }

    /// The vault's roles: admin, pending admin, freeze authority, the three watchers, the fee recipient.
    pub fn roles(&mut self) -> Result<Value, String> {
        let a = |w: [u8; 32]| hex(&as_address(&w));
        let views = ["admin()", "pendingAdmin()", "freezeAuthority()", "feeRecipient()"].map(|g| calldata(g, &[]));
        let watchers = (0..3).map(|i| calldata("watchers(uint256)", &[Abi::uint(i)]));
        self.views_together(views.into_iter().chain(watchers), |v| {
            let mut watchers = Vec::new();
            for i in 0..3u128 {
                watchers.push(a(v.view_word("watchers(uint256)", &[Abi::uint(i)], 0)?));
            }
            Ok(json!({
                "admin": a(v.getter("admin")?),
                "pending_admin": a(v.getter("pendingAdmin")?),
                "freeze_authority": a(v.getter("freezeAuthority")?),
                "fee_recipient": a(v.getter("feeRecipient")?),
                "watchers": watchers,
            }))
        })
    }

    /// The vault's logs of [`EVENTS`] in the blocks `from` to `to`, in one request: each one's topics, data and block.
    pub fn logs_between(&mut self, from: u64, to: u64) -> Result<Vec<Value>, String> {
        let topics: Vec<String> = EVENTS.iter().map(|e| hex(&keccak(e.as_bytes()))).collect();
        let r = self.rpc.call(
            "eth_getLogs",
            json!([{ "address": hex(&self.vault), "topics": [topics], "fromBlock": quantity(from), "toBlock": quantity(to) }]),
        )?;
        let logs = r.as_array().ok_or("eth_getLogs: the RPC did not answer with a list of logs")?;
        Ok(logs.iter().map(|l| json!({ "topics": l["topics"], "data": l["data"], "blockNumber": l["blockNumber"] })).collect())
    }

    /// The block this vault's lists go to: the newest when the first of them was asked for. The logs up to it are read
    /// then, in ranges of `chunk` blocks.
    fn listed(&mut self) -> Result<u64, String> {
        let to = match self.newest {
            Some(to) => to,
            None => self.block_number()?,
        };
        self.newest = Some(to);
        while self.next <= to {
            let end = (self.next + self.chunk.max(1) - 1).min(to);
            let more = self.logs_between(self.next, end)?;
            self.logs.extend(more);
            self.next = end + 1;
        }
        Ok(to)
    }

    /// The vault's logs of `event`, oldest first, up to the block its lists go to.
    fn list(&mut self, event: &str) -> Result<Vec<Value>, String> {
        let to = self.listed()?;
        let topic = keccak(event.as_bytes());
        let mut out = Vec::new();
        for log in &self.logs {
            let of_event = log["topics"][0].as_str().and_then(|t| unhex(t).ok()).is_some_and(|t| t == topic);
            if of_event && (log["blockNumber"].is_null() || parse_quantity(&log["blockNumber"], "a log's blockNumber")? <= to) {
                out.push(log.clone());
            }
        }
        Ok(out)
    }

    /// Every deposit, checked against the vault at one block (`eth.rs`'s `deposit_list`): `(block, deposits, root)`.
    pub fn deposit_list(&mut self) -> Result<(u64, Vec<DepositEvent>, Hash), String> {
        let block = self.listed()?;
        let mut deposits = Vec::new();
        for log in self.list(EV_DEPOSIT)? {
            if let Some(d) = deposit_of_log(&log)? {
                deposits.push(d);
            }
        }
        deposits.sort_by_key(|d| d.leaf_index);
        let count = self.next_leaf_index(Some(block))?;
        let root = word(&self.view("depositRoot()", &[], Some(block))?, 0)?;
        if deposits.len() as u64 != count {
            return Err(format!(
                "the provider returned {} Deposit events, the vault holds {count} leaves at block {block}: the list is incomplete",
                deposits.len()
            ));
        }
        let mut tree = IncrementalTree::new();
        for (i, d) in deposits.iter().enumerate() {
            if d.leaf_index != i as u64 {
                return Err(format!("leaf {i} is missing from the provider's list"));
            }
            tree.append(inbound::deposit_leaf(d.leaf_index, &d.depositor, &d.token, &d.amount, &d.commitment))
                .map_err(|_| "more than 2^32 leaves")?;
        }
        if tree.root() != root {
            return Err(format!(
                "the deposits the provider returned do not hash to the vault's depositRoot at block {block}: a changed or forged list"
            ));
        }
        Ok((block, deposits, root))
    }

    /// Every nullifier the vault has released (`Release` events, topic 1).
    pub fn released_nullifiers(&mut self) -> Result<Vec<Hash>, String> {
        let mut out = Vec::new();
        for log in self.list(EV_RELEASE)? {
            let t = log["topics"].as_array().and_then(|t| t.get(1)).ok_or("a Release log without its nullifier")?;
            out.push(hex32(t, "a Release log's nullifier")?);
        }
        Ok(out)
    }

    /// Every leaf index the vault has refunded (`Refund` events, topic 1).
    pub fn refunded_leaves(&mut self) -> Result<Vec<u64>, String> {
        let mut out = Vec::new();
        for log in self.list(EV_REFUND)? {
            let t = log["topics"].as_array().and_then(|t| t.get(1)).ok_or("a Refund log without its leaf index")?;
            out.push(as_u64(&hex32(t, "a Refund log's leaf index")?)?);
        }
        Ok(out)
    }

    /// Every accepted burn root, oldest first (`CheckpointFinalized` events, each confirmed by `burnRootStatus`).
    pub fn accepted_roots(&mut self) -> Result<Vec<AcceptedRoot>, String> {
        let mut finalized = Vec::new();
        for log in self.list(EV_FINALIZED)? {
            let topics = log["topics"].as_array().ok_or("a CheckpointFinalized log without topics")?;
            let index = as_u64(&hex32(topics.get(1).ok_or("no index topic")?, "index")?)?;
            let data = unhex(log["data"].as_str().unwrap_or("0x")).map_err(|e| format!("CheckpointFinalized data: {e}"))?;
            // data: parentState, burnRoot, burnCount, importedLeafCount, sunset, tipId, tipHash, n, t.
            let root = word(&data, 1)?;
            finalized.push((root, as_u64(&word(&data, 2)?)?, index));
        }
        let views: Vec<_> = finalized.iter().map(|(root, _, _)| calldata("burnRootStatus(bytes32)", &[Abi::W(*root)])).collect();
        self.views_together(views, |v| {
            let mut out = Vec::new();
            for (root, count, index) in finalized {
                let status = v.view("burnRootStatus(bytes32)", &[Abi::W(root)], None)?;
                if word(&status, 0)?[31] == 1 {
                    out.push(AcceptedRoot { root, count, index, finalized_at: as_u64(&word(&status, 1)?).unwrap_or(u64::MAX) });
                }
            }
            Ok(out)
        })
    }

    /// The vault's accepted roots with each one's release delay for `token` (what `release_by_rule` takes), and now.
    pub fn roots_for_release(&mut self, token: &Address) -> Result<Value, String> {
        let accepted = self.accepted_roots()?;
        let views: Vec<_> = accepted.iter().map(|r| calldata("releaseDelayFor(address,uint256)", &[Abi::addr(token), Abi::uint(u128::from(r.index))])).collect();
        let roots = self.views_together(views, |v| {
            let mut roots = Vec::new();
            for r in &accepted {
                let delay = v.release_delay_for(token, r.index)?;
                roots.push(json!({ "root": hex(&r.root), "count": r.count, "index": r.index, "finalized_at": r.finalized_at, "delay": delay }));
            }
            Ok(roots)
        })?;
        Ok(json!({ "roots": roots, "now": self.now()? }))
    }

    /// A transaction's receipt, waiting for it up to `polls` reads (a local chain mines at once).
    pub fn receipt(&mut self, hash: &str, polls: u32) -> Result<Value, String> {
        for i in 0..polls.max(1) {
            let r = self.rpc.call("eth_getTransactionReceipt", json!([hash]))?;
            if !r.is_null() {
                return Ok(r);
            }
            if i + 1 < polls {
                std::thread::sleep(std::time::Duration::from_millis(500));
            }
        }
        Err(format!("no receipt for {hash} after {polls} reads"))
    }

    /// Which path answered, and how many calls it made.
    pub fn report(&self) -> Value {
        self.rpc.report()
    }
}

/// A receipt's status (`0x1`), block number and the `Deposit` event `vault` emitted in it, if any (a log of the same
/// shape from any other address is not the vault's).
pub(crate) fn receipt_summary(r: &Value, vault: &Address) -> Result<(bool, u64, Option<DepositEvent>), String> {
    let status = r["status"].as_str() == Some("0x1");
    let block = parse_quantity(&r["blockNumber"], "the receipt's blockNumber")?;
    let mut deposit = None;
    for log in r["logs"].as_array().into_iter().flatten() {
        let from_vault = log["address"].as_str().and_then(|a| unhex(a).ok()).is_some_and(|a| a.as_slice() == vault.as_slice());
        if !from_vault {
            continue;
        }
        if let Some(d) = deposit_of_log(log)? {
            deposit = Some(d);
        }
    }
    Ok((status, block, deposit))
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;

    #[test]
    fn selectors_are_the_known_ones() {
        // ERC-20 and the vault's deposit, as every tool computes them.
        assert_eq!(hex(&selector("approve(address,uint256)")), "0x095ea7b3");
        assert_eq!(hex(&selector("transfer(address,uint256)")), "0xa9059cbb");
        assert_eq!(hex(&selector("balanceOf(address)")), "0x70a08231");
        // keccak("") (the empty string's hash, a classic vector).
        assert_eq!(hex(&keccak(b"")), "0xc5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470");
    }

    #[test]
    fn a_dynamic_tuple_is_encoded_with_offsets() {
        // f(uint256, uint256[]) with (1, [2, 3]): head 1, offset 0x40; tail: 2, 2, 3 (Solidity's ABI spec example
        // shape).
        let data = encode_seq(&[Abi::uint(1), Abi::Arr(vec![Abi::uint(2), Abi::uint(3)])]);
        let words: Vec<u64> = (0..data.len() / 32).map(|i| as_u64(&word(&data, i).unwrap()).unwrap()).collect();
        assert_eq!(words, vec![1, 0x40, 2, 2, 3]);
        // A static tuple is inline; a dynamic one behind an offset.
        let st = encode_seq(&[Abi::Tup(vec![Abi::uint(7), Abi::uint(8)]), Abi::uint(9)]);
        assert_eq!(st.len(), 96);
        let dy = encode_seq(&[Abi::uint(5), Abi::Tup(vec![Abi::Arr(vec![Abi::uint(1)]), Abi::uint(4)])]);
        let w: Vec<u64> = (0..dy.len() / 32).map(|i| as_u64(&word(&dy, i).unwrap()).unwrap()).collect();
        // 5, offset 0x40 -> tuple: offset 0x40 (relative to the tuple), 4, then the array: 1, 1.
        assert_eq!(w, vec![5, 0x40, 0x40, 4, 1, 1]);
        // bytes: length, then padded to a whole word.
        let b = encode_seq(&[Abi::Bytes(vec![0x5e, 0xa1])]);
        assert_eq!(b.len(), 96);
        assert_eq!(as_u64(&word(&b, 0).unwrap()).unwrap(), 0x20);
        assert_eq!(as_u64(&word(&b, 1).unwrap()).unwrap(), 2);
        assert_eq!(&b[64..66], &[0x5e, 0xa1]);
    }

    #[test]
    fn eip55_checksums() {
        // EIP-55's own examples and anvil's first account.
        let a = |h: &str| -> Address { crate::unhex(h).unwrap().try_into().unwrap() };
        assert_eq!(checksum(&a("5aaeb6053f3e94c9b9a09f33669435e7ef1beaed")), "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed");
        assert_eq!(checksum(&a("fb6916095ca1df60bb79ce92ce3ea74c37c5d359")), "0xfB6916095ca1df60bB79Ce92cE3Ea74c37c5d359");
        assert_eq!(checksum(&a("f39fd6e51aad88f6f4ce6ab8827279cfffb92266")), "0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266");
    }

    #[test]
    fn quantities_without_leading_zeros_parse() {
        assert_eq!(parse_quantity(&json!("0x9"), "q").unwrap(), 9);
        assert_eq!(parse_quantity(&json!("0x1b4"), "q").unwrap(), 436);
        assert_eq!(parse_quantity(&json!("0x0"), "q").unwrap(), 0);
        assert!(parse_quantity(&json!("0xzz"), "q").is_err());
    }

    #[test]
    fn decimal_and_arrays_decode() {
        let mut w = [0u8; 32];
        w[16..].copy_from_slice(&10_000_000_000_000_000u128.to_be_bytes());
        assert_eq!(dec(&w), "10000000000000000");
        assert_eq!(dec(&[0u8; 32]), "0");
        assert_eq!(dec(&[0xffu8; 32]), "115792089237316195423570985008687907853269984665640564039457584007913129639935");
        let ret = encode_seq(&[Abi::boolean(true), Abi::Arr(vec![Abi::uint(10), Abi::uint(20)])]);
        let a = word_array(&ret, 1).unwrap();
        assert_eq!(a.iter().map(|w| as_u64(w).unwrap()).collect::<Vec<_>>(), vec![10, 20]);
    }

    #[test]
    fn a_deposit_log_decodes() {
        let depositor = [0x11u8; 20];
        let token = [0u8; 20];
        let data = encode_seq(&[Abi::uint(3), Abi::uint(7), Abi::uint(1_000), Abi::W([0xccu8; 32])]);
        let log = json!({
            "topics": [hex(&keccak(EV_DEPOSIT.as_bytes())), hex(&Abi::addr(&depositor).encode()), hex(&Abi::addr(&token).encode())],
            "data": hex(&data),
            "blockNumber": "0x2a",
        });
        let d = deposit_of_log(&log).unwrap().unwrap();
        assert_eq!((d.depositor, d.token, d.j, d.leaf_index, d.block), (depositor, token, 3, 7, 42));
        assert_eq!(as_u128(&d.amount).unwrap(), 1_000);
        assert_eq!(d.commitment, [0xcc; 32]);
        // Another event of the vault is not a deposit.
        let other = json!({ "topics": [hex(&keccak(EV_REFUND.as_bytes()))], "data": "0x" });
        assert!(deposit_of_log(&other).unwrap().is_none());
    }

    /// Foundry's `cast calldata "aggregate3((address,bool,bytes)[])"` of the vault's `retired()` and `globalCap(1)`.
    const CAST_CALL: &str = "0x82ad56cb00000000000000000000000000000000000000000000000000000000000000200000000000000000000000000000000000000000000000000000000000000002000000000000000000000000000000000000000000000000000000000000004000000000000000000000000000000000000000000000000000000000000000e00000000000000000000000001f4ee38caec1e59427137ee36d47540cb8be71120000000000000000000000000000000000000000000000000000000000000001000000000000000000000000000000000000000000000000000000000000006000000000000000000000000000000000000000000000000000000000000000042eb38ae0000000000000000000000000000000000000000000000000000000000000000000000000000000001f4ee38caec1e59427137ee36d47540cb8be71120000000000000000000000000000000000000000000000000000000000000001000000000000000000000000000000000000000000000000000000000000006000000000000000000000000000000000000000000000000000000000000000240eb2d6fe000000000000000000000000000000000000000000000000000000000000000100000000000000000000000000000000000000000000000000000000";
    /// Foundry's `cast abi-encode "f((bool,bytes)[])"` of a word, a failed call and an empty answer.
    const CAST_ANSWER: &str = "0x00000000000000000000000000000000000000000000000000000000000000200000000000000000000000000000000000000000000000000000000000000003000000000000000000000000000000000000000000000000000000000000006000000000000000000000000000000000000000000000000000000000000000e00000000000000000000000000000000000000000000000000000000000000160000000000000000000000000000000000000000000000000000000000000000100000000000000000000000000000000000000000000000000000000000000400000000000000000000000000000000000000000000000000000000000000020000000000000000000000000000000000000000000000000000000000000000100000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000040000000000000000000000000000000000000000000000000000000000000000408c379a000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000100000000000000000000000000000000000000000000000000000000000000400000000000000000000000000000000000000000000000000000000000000000";

    #[test]
    fn several_views_in_one_call_are_written_and_read_as_foundry_writes_them() {
        let vault: Address = crate::unhex("1f4ee38caec1e59427137ee36d47540cb8be7112").unwrap().try_into().unwrap();
        let one = |data| Abi::Tup(vec![Abi::addr(&vault), Abi::boolean(true), Abi::Bytes(data)]);
        let calls = vec![one(calldata("retired()", &[])), one(calldata("globalCap(uint8)", &[Abi::uint(1)]))];
        assert_eq!(hex(&calldata("aggregate3((address,bool,bytes)[])", &[Abi::Arr(calls)])), CAST_CALL);
        let answer = crate::unhex(CAST_ANSWER).unwrap();
        let yes = Abi::uint(1).encode();
        assert_eq!(aggregated(&answer, 3), Some(vec![Some(yes.as_slice()), None, Some(&[])]));
        // Another number of answers than calls, nothing at all, an answer cut short, an offset or a length that points
        // outside of it: no answer.
        assert_eq!((aggregated(&answer, 2), aggregated(&answer, 4)), (None, None));
        for end in 0..answer.len() {
            assert_eq!(aggregated(&answer[..end], 3), None, "cut at {end}");
        }
        for at in (0..answer.len()).step_by(32) {
            for far in [Abi::W([0xff; 32]).encode(), Abi::uint(u128::from(u64::MAX)).encode(), Abi::uint(1 << 20).encode()] {
                let mut bad = answer.clone();
                bad[at..at + 32].copy_from_slice(&far);
                let read = aggregated(&bad, 3);
                assert!(read.is_none() || read.unwrap().iter().flatten().map(|a| a.len()).sum::<usize>() <= bad.len(), "word {at}");
            }
        }
        // Three calls given the same 64 KiB: more than the answer holds.
        let big = vec![7u8; 1 << 16];
        let mut same = [Abi::uint(0x20).encode(), Abi::uint(3).encode()].concat();
        same.extend(Abi::uint(0x60).encode().repeat(3));
        same.extend([Abi::uint(1).encode(), Abi::uint(0x40).encode(), Abi::uint(big.len() as u128).encode(), big].concat());
        assert_eq!(aggregated(&same, 3), None);
    }

    /// The calls of an `aggregate3` request (as [`calldata`] writes them): contract and calldata.
    fn calls_of(data: &[u8]) -> Vec<(Address, Vec<u8>)> {
        let uint = |at: usize| as_u64(&data[at..at + 32].try_into().unwrap()).unwrap() as usize;
        let first = 4 + uint(4) + 32;
        (0..uint(first - 32))
            .map(|k| {
                let item = first + uint(first + 32 * k);
                assert_eq!(uint(item + 32), 1, "one that fails does not fail the others");
                let bytes = item + uint(item + 64);
                (data[item + 12..item + 32].try_into().unwrap(), data[bytes + 32..bytes + 32 + uint(bytes)].to_vec())
            })
            .collect()
    }

    const ETHER: Address = [0; 20];
    pub(crate) const COIN: Address = [0xc0; 20];

    /// A vault with ETH (one denomination) and the token COIN (three), 7 deposits and `checkpoints` finalized checkpoints,
    /// on a chain at block 1000 with or without Multicall3: every view answered with words of its own (the hash of what
    /// was asked), so that no answer passes for another's. `asked`: the views of each `eth_call`, one or several.
    pub(crate) struct Chain {
        pub vault: Address,
        pub checkpoints: u64,
        pub multicall: bool,
        /// Views that fail (by their selector), alone or together.
        pub fails: Vec<[u8; 4]>,
        pub asked: std::sync::Arc<std::sync::Mutex<Vec<usize>>>,
    }

    impl Chain {
        fn view(&self, to: &Address, data: &[u8]) -> Option<Vec<u8>> {
            let of_the_token = [selector("symbol()"), selector("decimals()")].iter().any(|s| data.starts_with(s));
            if self.fails.iter().any(|f| data.starts_with(f)) || *to != if of_the_token { COIN } else { self.vault } {
                return None;
            }
            // A number below 2^32, the same for the same question alone.
            let own = |n: u8| Abi::uint(u128::from(u32::from_be_bytes(keccak(&[to.as_slice(), data, &[n]].concat())[..4].try_into().unwrap())));
            let of = |signature: &str| data.starts_with(&selector(signature));
            Some(if of("tokenConfig(address)") {
                let coin = data[4..].ends_with(&COIN);
                let amounts = (0..if coin { 3 } else { 1 }).map(own).collect();
                encode_seq(&[Abi::boolean(true), Abi::boolean(coin), own(10), own(11), Abi::Arr(amounts)])
            } else if of("feeState(address)") {
                encode_seq(&[Abi::uint(u128::from(data[35] & 7)), own(1)])
            } else if of("symbol()") {
                encode_seq(&[Abi::Bytes(b"COIN".to_vec())])
            } else if of("decimals()") {
                Abi::uint(6).encode()
            } else if of("retired()") {
                Abi::boolean(false).encode()
            } else if of("nextLeafIndex()") {
                Abi::uint(7).encode()
            } else if of("burnRootStatus(bytes32)") {
                // Every other root is accepted.
                encode_seq(&[Abi::boolean(data[35] % 2 == 1), own(1)])
            } else {
                encode_seq(&[own(1), own(2), own(3), own(4)])
            })
        }

        /// What the chain's RPC answers.
        pub(crate) fn answer(&self, method: &str, p: &Value) -> Value {
            match method {
                "eth_call" => {
                    assert_eq!(p[1], "latest");
                    let to: Address = unhex(p[0]["to"].as_str().unwrap()).unwrap().try_into().unwrap();
                    let data = unhex(p[0]["data"].as_str().unwrap()).unwrap();
                    if to != MULTICALL3 {
                        self.asked.lock().unwrap().push(1);
                        return self.view(&to, &data).map_or_else(|| json!({ "error": { "code": 3, "message": "execution reverted" } }), |a| json!(hex(&a)));
                    }
                    let calls = calls_of(&data);
                    self.asked.lock().unwrap().push(calls.len());
                    if !self.multicall {
                        return json!("0x");
                    }
                    let each = calls.iter().map(|(to, data)| self.view(to, data));
                    let each = each.map(|a| Abi::Tup(vec![Abi::boolean(a.is_some()), Abi::Bytes(a.unwrap_or_else(|| vec![8, 0xc3, 0x79, 0xa0]))]));
                    json!(hex(&encode_seq(&[Abi::Arr(each.collect())])))
                }
                "eth_blockNumber" => json!("0x3e8"),
                "eth_getBlockByNumber" => json!({ "number": p[0], "hash": hex(&keccak(p[0].as_str().unwrap().as_bytes())), "timestamp": "0x64" }),
                "eth_getLogs" => {
                    let log = |event: &str, topic: Vec<u8>, data: Vec<u8>, block: u64| {
                        json!({ "topics": [hex(&keccak(event.as_bytes())), hex(&topic)], "data": hex(&data), "blockNumber": quantity(block), "address": hex(&self.vault) })
                    };
                    let finalized = (0..self.checkpoints).map(|k| {
                        let words = [0, k, k + 1].map(|n| Abi::uint(u128::from(n)));
                        log(EV_FINALIZED, Abi::uint(u128::from(k)).encode(), encode_seq(&words), 900)
                    });
                    let all = std::iter::once(log(EV_TOKEN_REGISTERED, Abi::addr(&COIN).encode(), Vec::new(), 5)).chain(finalized);
                    let number = |k: &str| parse_quantity(&p[0][k], k).unwrap();
                    all.filter(|l| (number("fromBlock")..=number("toBlock")).contains(&parse_quantity(&l["blockNumber"], "b").unwrap())).collect()
                }
                m => panic!("{m}"),
            }
        }
    }

    /// A [`Chain`]'s vault, and what it is asked.
    fn chain(multicall: bool, fails: &[&str], checkpoints: u64) -> (Vault, std::sync::Arc<std::sync::Mutex<Vec<usize>>>) {
        let asked = std::sync::Arc::new(std::sync::Mutex::new(Vec::new()));
        let fails = fails.iter().map(|f| selector(f)).collect();
        let chain = Chain { vault: [0x11; 20], checkpoints, multicall, fails, asked: asked.clone() };
        let url = crate::net::tests::http_stand_in(move |req| (200, crate::net::tests::rpc_answer(req, &|method, p| chain.answer(method, p))));
        (Vault::new(&json!({ "via": "http", "rpc_url": url }), [0x11; 20], 1).unwrap(), asked)
    }

    fn taken(asked: &std::sync::Mutex<Vec<usize>>) -> Vec<usize> {
        std::mem::take(&mut *asked.lock().unwrap())
    }

    #[test]
    fn the_registry_of_every_token_takes_two_requests_and_is_what_view_by_view_gives() {
        let (mut alone, asked_alone) = chain(false, &[], 0);
        let by_view = alone.registries(&[ETHER, COIN]).unwrap();
        // Both requests for several views are refused; then each view by itself: 8 a token, 2 of the ERC-20, 8 of the vault,
        // and the fees of 4 denominations.
        let asked = taken(&asked_alone);
        assert_eq!((asked[0], asked.iter().filter(|n| **n == 1).count(), asked.iter().filter(|n| **n == 4).count(), asked.len()), (26, 30, 1, 32), "{asked:?}");

        let (mut v, asked) = chain(true, &[], 0);
        let together = v.registries(&[ETHER, COIN]).unwrap();
        assert_eq!(taken(&asked), [26, 4]);
        assert_eq!(together, by_view);
        assert!(v.ahead.is_empty());
        let (tokens, whole) = &together;
        assert_eq!((&tokens[0]["token"], &tokens[0]["symbol"], &tokens[0]["decimals"]), (&json!(hex(&ETHER)), &json!("ETH"), &json!(18)));
        assert_eq!((&tokens[1]["token"], &tokens[1]["symbol"], &tokens[1]["decimals"]), (&json!(hex(&COIN)), &json!("COIN"), &json!(6)));
        let denominations = |t: usize| tokens[t]["denominations"].as_array().unwrap();
        assert_eq!((denominations(0).len(), denominations(1).len()), (1, 3));
        // Each fee is the answer to its own question: this token, its schedule, this denomination.
        for (t, token) in [ETHER, COIN].iter().enumerate() {
            let schedule = v.fee_state(token).unwrap().0;
            assert_eq!(tokens[t]["fee_schedule"], schedule);
            for (d, shown) in denominations(t).iter().enumerate() {
                let fees = v.fees(token, schedule, d as u8).unwrap().map(|f| dec(&f));
                assert_eq!(["mint_fee", "relay_fee", "burn_fee", "checkpoint_fee"].map(|k| shown[k].as_str().unwrap().to_string()), fees);
                assert_eq!(shown["index"], d);
            }
        }
        assert_eq!(whole["retired"], false);
        assert_eq!(v.registry(&COIN).unwrap(), json!({ "token": tokens[1], "vault": whole }));
    }

    #[test]
    fn a_view_that_fails_in_the_one_request_is_asked_for_by_itself_and_says_what_is_wrong() {
        let (mut v, asked) = chain(true, &["escrowed(address)"], 0);
        let e = v.registries(&[ETHER]).unwrap_err();
        assert!(e.contains("escrowed(address)") && e.contains("execution reverted"), "{e}");
        assert_eq!(taken(&asked), [16, 1], "the one request, and the failed view again");
        assert!(v.ahead.is_empty(), "nothing of a call that failed is kept for a later one");
        // An ERC-20 without a symbol has its address's start for one, as before.
        let (mut v, _) = chain(true, &["symbol()", "decimals()"], 0);
        let (tokens, _) = v.registries(&[COIN]).unwrap();
        assert_eq!((&tokens[0]["symbol"], &tokens[0]["decimals"]), (&json!("0xc0c0c0…"), &json!(18)));
    }

    /// What a release paid is what the recipient's balance grew by in its block: neither what it got or spent since, nor
    /// nothing because the relayer had sent the release before this module read the balance (abc-5, 23 December).
    #[test]
    fn what_a_release_paid_is_read_in_its_own_block() {
        let url = crate::net::tests::http_stand_in(|request| {
            (200, crate::net::tests::rpc_answer(request, &|method, p| {
                assert_eq!((method, p[0].as_str()), ("eth_getBalance", Some("0x0404040404040404040404040404040404040404")));
                json!(match p[1].as_str().unwrap() {
                    "0x9" => "0x32",
                    "0xa" => "0x3e8", // the release, in block 10
                    "0xb" => "0x7",   // spent since
                    other => panic!("asked for the balance at {other}"),
                })
            }))
        });
        let mut v = Vault::new(&json!({ "via": "http", "rpc_url": url }), [9; 20], 0).unwrap();
        assert_eq!(v.paid_in(&[4; 20], 10).unwrap(), 1000 - 50);
        assert_eq!(v.paid_in(&[4; 20], 11).unwrap(), 0, "a block in which it spent more than it got");
    }

    #[test]
    fn the_roots_a_release_can_use_take_as_many_requests_for_five_hundred_checkpoints_as_for_five() {
        let read = |multicall: bool, checkpoints: u64| {
            let (mut v, asked) = chain(multicall, &[], checkpoints);
            (v.roots_for_release(&COIN).unwrap(), taken(&asked))
        };
        let (few, asked) = read(true, 5);
        assert_eq!(asked, [5, 2], "each root's status, then the accepted ones' delays");
        assert_eq!(few, read(false, 5).0);
        let roots = few["roots"].as_array().unwrap();
        assert_eq!(roots.iter().map(|r| (r["index"].as_u64().unwrap(), r["count"].as_u64().unwrap())).collect::<Vec<_>>(), [(1, 2), (3, 4)]);
        let (many, asked) = read(true, 500);
        assert_eq!((many["roots"].as_array().unwrap().len(), asked), (250, vec![200, 200, 100, 200, 50]));
        // The vault's roles too.
        let ((mut v, asked), (mut alone, _)) = (chain(true, &[], 0), chain(false, &[], 0));
        assert_eq!(v.roles().unwrap(), alone.roles().unwrap());
        assert_eq!(taken(&asked), [7]);
    }
}
