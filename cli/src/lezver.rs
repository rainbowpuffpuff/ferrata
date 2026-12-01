//! The LEZ version a sequencer endpoint runs, checked before anything is signed or sent.
//!
//! This ferrata is built for one LEZ tag (its features: none for v0.4.0-rc1, `lez-rc2`, `lez-rc3`, `lez-040` for
//! v0.4.0, `lez-041` for v0.4.1), and LEZ v0.4.0 changed the transaction, fee and block formats (LEZ #1107 receipts, #1135 rotating keys,
//! #1144 actor authorities): a transaction built for one is refused by the other, after the user has signed it, or a
//! read misdecodes. LEZ v0.4.0 added `getSequencerStatus`; an earlier sequencer answers it with JSON-RPC error -32601
//! (method not found), and so does the test network's gateway for a method it does not forward
//! (deploy/testnet/host/bin/ferrata-gateway: HTTP 403 with error -32601). A v0.4.0 sequencer still bootstrapping
//! answers it too, with `state: "bootstrapping"`; v0.4.0's own "not online yet" error, -31902, which only v0.4.0 has and
//! which its other methods give while it bootstraps, is read as v0.4.0 too. The gateway's rule holds while it fronts an rc3
//! sequencer: a gateway in front of a v0.4.0 sequencer must forward `getSequencerStatus` (and `getTransactionReceipt`),
//! or every client reads that network as "before v0.4.0" (P2's v0.4.0 redeploy notes).
//!
//! LEZ v0.4.1 (LEZ #1168) bound every signature to the zone its chain runs in and added `getZoneId` for it: a
//! v0.4.0-family status is followed by one `getZoneId` call, whose presence (v0.4.1) or method-not-found error (-32601,
//! v0.4.0) tells the two apart. A gateway in front of a v0.4.1 sequencer must forward `getZoneId` too, or every client
//! reads that network as v0.4.0.
//!
//! A deposit (Ethereum side) is checked too: it commits to a LEZ account of this build's key tree, and LEZ v0.4.0
//! makes a public account's id differently (from the account secret's first key state, before it from the public key).

use std::time::Duration;

use alloy::transports::http::reqwest;
use anyhow::{anyhow, bail, Context as _, Result};

/// The LEZ tag this binary is built for.
pub const BUILT_FOR: &str = if cfg!(feature = "lez-041") {
    "v0.4.1"
} else if cfg!(feature = "lez-040") {
    "v0.4.0"
} else if cfg!(feature = "lez-rc3") {
    "v0.4.0-rc3"
} else if cfg!(feature = "lez-rc2") {
    "v0.4.0-rc2"
} else {
    "v0.4.0-rc1"
};

/// What a sequencer's answers say of its LEZ.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum NetworkLez {
    /// It serves `getSequencerStatus` but not `getZoneId`: LEZ v0.4.0.
    V040,
    /// It serves `getZoneId` too (LEZ #1168 bound every signature to the zone it returns): LEZ v0.4.1.
    V041,
    /// It does not serve `getSequencerStatus` (-32601): a LEZ before v0.4.0 (the test network runs v0.4.0-rc3).
    BeforeV040,
}

/// LEZ v0.4.0's error while a sequencer bootstraps from its channel (`SEQUENCER_IS_NOT_ONLINE_ERROR_CODE`).
const NOT_ONLINE: i64 = -31902;
const METHOD_NOT_FOUND: i64 = -32601;

/// The network's LEZ from the HTTP status and body of its answer to `getSequencerStatus`.
pub fn classify(rpc: &str, status: u16, body: &[u8]) -> Result<NetworkLez> {
    let reply: serde_json::Value = serde_json::from_slice(body).map_err(|e| {
        anyhow!("the LEZ sequencer {rpc} answered getSequencerStatus with HTTP {status} and no JSON-RPC reply: {e}")
    })?;
    if let Some(code) = reply.pointer("/error/code").and_then(serde_json::Value::as_i64) {
        return match code {
            METHOD_NOT_FOUND => Ok(NetworkLez::BeforeV040),
            NOT_ONLINE => Ok(NetworkLez::V040),
            _ => bail!(
                "the LEZ sequencer {rpc} answered getSequencerStatus with error {code} ({}): its LEZ version is unknown, \
                 nothing was signed or sent",
                reply.pointer("/error/message").and_then(serde_json::Value::as_str).unwrap_or("no message")
            ),
        };
    }
    // v0.4.0's `SequencerStatus`, tagged by `state` (lez/sequencer/service/protocol/src/lib.rs): any other result (a
    // stand-in's null) says nothing of the version.
    let state = reply.pointer("/result/state").and_then(serde_json::Value::as_str);
    if (200..300).contains(&status) && matches!(state, Some("online" | "bootstrapping")) {
        return Ok(NetworkLez::V040);
    }
    bail!(
        "the LEZ sequencer {rpc} answered getSequencerStatus with HTTP {status} and neither a sequencer status nor an \
         error: its LEZ version is unknown, nothing was signed or sent"
    )
}

/// The refusal for a network of another LEZ than `built` (exact text; tests/lez_version.rs quotes it).
pub fn refusal(built: &str, network: NetworkLez, rpc: &str) -> String {
    match network {
        NetworkLez::BeforeV040 => format!(
            "refused before anything was signed or sent: this ferrata is built for LEZ {built}, but the sequencer at \
             {rpc} runs a LEZ before v0.4.0 (it does not serve getSequencerStatus, which v0.4.0 added); for the test \
             network (LEZ v0.4.0-rc3) use the ferrata deploy/testnet/cli-rc3/build.sh builds"
        ),
        NetworkLez::V040 => format!(
            "refused before anything was signed or sent: this ferrata is built for LEZ {built}, but the sequencer at \
             {rpc} runs LEZ v0.4.0 (it serves getSequencerStatus); use the ferrata cli/v040/build.sh builds"
        ),
        NetworkLez::V041 => format!(
            "refused before anything was signed or sent: this ferrata is built for LEZ {built}, but the sequencer at \
             {rpc} runs LEZ v0.4.1 (it serves getZoneId, which v0.4.0 does not; LEZ #1168 bound every signature to the \
             zone it returns); build this ferrata with LEZ_TAG=v0.4.1 cli/v040/build.sh"
        ),
    }
}

/// The refusal of a deposit to send without a sequencer to read the network's LEZ from (exact text; tests quote it).
pub fn deposit_needs_sequencer(built: &str) -> String {
    format!(
        "refused before anything was signed or sent: a deposit commits to a LEZ account of this ferrata's key tree, \
         which LEZ v0.4.0 changed, so this ferrata (built for LEZ {built}) reads the network's LEZ version first: pass \
         --sequencer (or FERRATA_SEQUENCER) with the zone's sequencer RPC"
    )
}

/// What [`require_for_deposit`] returns, and what [`crate::flow::deposit`] takes: the deposit's LEZ check was made. Only
/// this module makes one (its field is private), so no caller of the library deposits without the check.
#[derive(Clone, Copy, Debug)]
pub struct DepositCheck(());

/// Before a deposit: the network's LEZ whenever a sequencer is named; without one, a v0.4.0 or v0.4.1 build sends
/// nothing (the deployed network runs v0.4.0-rc3, whose builds keep depositing as before).
pub async fn require_for_deposit(rpc: Option<&str>, send: bool) -> Result<DepositCheck> {
    match rpc {
        Some(rpc) => require(rpc).await.map(|_| DepositCheck(())),
        None if send && matches!(BUILT_FOR, "v0.4.0" | "v0.4.1") => bail!(deposit_needs_sequencer(BUILT_FOR)),
        None => Ok(DepositCheck(())),
    }
}

/// Whether a binary built for `built` may sign and send on a network of `network`.
pub fn check_for(built: &str, network: NetworkLez, rpc: &str) -> Result<()> {
    match (built, network) {
        ("v0.4.0", NetworkLez::V040) | ("v0.4.1", NetworkLez::V041) => Ok(()),
        (built, NetworkLez::BeforeV040) if !matches!(built, "v0.4.0" | "v0.4.1") => Ok(()),
        _ => bail!(refusal(built, network, rpc)),
    }
}

/// How long [`probe`] waits for an answer.
pub const PROBE_TIMEOUT: Duration = Duration::from_secs(30);

/// Asks the sequencer at `rpc` for its status (one JSON-RPC call, nothing signed).
pub async fn probe(rpc: &str) -> Result<NetworkLez> {
    probe_within(rpc, PROBE_TIMEOUT).await
}

/// [`probe`] with another timeout (the chain service checks a candidate sequencer within its own probe time).
pub async fn probe_within(rpc: &str, timeout: Duration) -> Result<NetworkLez> {
    let client = reqwest::Client::builder().timeout(timeout).build()?;
    let (status, bytes) = ask(rpc, &client, "getSequencerStatus").await?;
    match classify(rpc, status, &bytes)? {
        // v0.4.0 and v0.4.1 answer getSequencerStatus alike: v0.4.1's getZoneId tells them apart (nothing is signed
        // with either answer, and a read-only call is safe to make on both).
        NetworkLez::V040 => {
            let (status, bytes) = ask(rpc, &client, "getZoneId").await?;
            classify_zone(rpc, status, &bytes)
        }
        before => Ok(before),
    }
}

/// One JSON-RPC POST of `method` to `rpc`: its HTTP status and body.
async fn ask(rpc: &str, client: &reqwest::Client, method: &str) -> Result<(u16, Vec<u8>)> {
    let body = serde_json::json!({ "jsonrpc": "2.0", "id": 1, "method": method, "params": [] });
    let res = client
        .post(rpc)
        .header("content-type", "application/json")
        .body(body.to_string())
        .send()
        .await
        .with_context(|| format!("the LEZ sequencer {rpc} does not answer"))?;
    let status = res.status().as_u16();
    let bytes = res.bytes().await.with_context(|| format!("reading the LEZ sequencer {rpc}'s answer"))?;
    Ok((status, bytes.to_vec()))
}
pub async fn require(rpc: &str) -> Result<NetworkLez> {
    require_within(rpc, PROBE_TIMEOUT).await
}

/// [`require`] with another timeout.
pub async fn require_within(rpc: &str, timeout: Duration) -> Result<NetworkLez> {
    let network = probe_within(rpc, timeout).await?;
    check_for(BUILT_FOR, network, rpc)?;
    Ok(network)
}

/// What a sequencer's answer to `getZoneId` says of its LEZ, once `getSequencerStatus` has said v0.4.0: v0.4.1 serves
/// it (LEZ #1168 bound every signature to the zone it returns), v0.4.0 answers method-not-found. A v0.4.1 sequencer
/// still bootstrapping answers it with its not-online error, as it answers every method.
pub fn classify_zone(rpc: &str, status: u16, body: &[u8]) -> Result<NetworkLez> {
    let reply: serde_json::Value = serde_json::from_slice(body).map_err(|e| {
        anyhow!("the LEZ sequencer {rpc} answered getZoneId with HTTP {status} and no JSON-RPC reply: {e}")
    })?;
    if let Some(code) = reply.pointer("/error/code").and_then(serde_json::Value::as_i64) {
        return match code {
            METHOD_NOT_FOUND => Ok(NetworkLez::V040),
            NOT_ONLINE => Ok(NetworkLez::V041),
            _ => bail!(
                "the LEZ sequencer {rpc} answered getZoneId with error {code} ({}): its LEZ version is unknown, \
                 nothing was signed or sent",
                reply.pointer("/error/message").and_then(serde_json::Value::as_str).unwrap_or("no message")
            ),
        };
    }
    // LEZ serves a zone id as its ChannelId: 64 lowercase hex digits, no prefix (`serde_with::hex::Hex`, LEZ's test
    // `ids_serialize_as_lowercase_hex`); a `0x` in front is taken too.
    let zone = reply.pointer("/result").and_then(serde_json::Value::as_str).map(|z| z.strip_prefix("0x").unwrap_or(z));
    if (200..300).contains(&status) && zone.is_some_and(|z| z.len() == 64 && z.bytes().all(|b| b.is_ascii_hexdigit())) {
        return Ok(NetworkLez::V041);
    }
    bail!(
        "the LEZ sequencer {rpc} answered getZoneId with HTTP {status} and neither a zone id nor an error: its LEZ \
         version is unknown, nothing was signed or sent"
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use tokio::io::{AsyncReadExt as _, AsyncWriteExt as _};

    const RPC: &str = "http://127.0.0.1:1/rpc";

    #[test]
    fn answers_classify() {
        let ok = br#"{"jsonrpc":"2.0","id":1,"result":{"state":"online","height":7,"isOurTurn":true}}"#;
        assert_eq!(classify(RPC, 200, ok).unwrap(), NetworkLez::V040);
        let replaying = br#"{"jsonrpc":"2.0","id":1,"result":{"state":"bootstrapping","targetSlot":9,"replayedUpToSlot":null,"height":null}}"#;
        assert_eq!(classify(RPC, 200, replaying).unwrap(), NetworkLez::V040);
        // A stand-in answering every method with null names no version.
        assert!(classify(RPC, 200, br#"{"jsonrpc":"2.0","id":1,"result":null}"#).is_err());
        let boot = br#"{"jsonrpc":"2.0","id":1,"error":{"code":-31902,"message":"Sequencer is not online yet"}}"#;
        assert_eq!(classify(RPC, 200, boot).unwrap(), NetworkLez::V040);
        let rc3 = br#"{"jsonrpc":"2.0","id":1,"error":{"code":-32601,"message":"Method not found"}}"#;
        assert_eq!(classify(RPC, 200, rc3).unwrap(), NetworkLez::BeforeV040);
        // The test network's gateway (rc3): a method it does not forward.
        let gw = br#"{"jsonrpc":"2.0","id":1,"error":{"code":-32601,"message":"method getSequencerStatus is not served by this gateway"}}"#;
        assert_eq!(classify(RPC, 403, gw).unwrap(), NetworkLez::BeforeV040);
        let other = br#"{"jsonrpc":"2.0","id":1,"error":{"code":-32603,"message":"Internal error"}}"#;
        assert!(classify(RPC, 200, other).unwrap_err().to_string().contains("error -32603 (Internal error)"));
        assert!(classify(RPC, 502, b"<html>Bad Gateway</html>").unwrap_err().to_string().contains("HTTP 502"));
        assert!(classify(RPC, 500, br#"{"jsonrpc":"2.0","id":1,"result":1}"#).is_err());
    }

    #[test]
    fn refusals_are_exact() {
        assert!(check_for("v0.4.0", NetworkLez::V040, RPC).is_ok());
        assert!(check_for("v0.4.0-rc3", NetworkLez::BeforeV040, RPC).is_ok());
        assert!(check_for("v0.4.0-rc1", NetworkLez::BeforeV040, RPC).is_ok());
        assert_eq!(
            check_for("v0.4.0", NetworkLez::BeforeV040, RPC).unwrap_err().to_string(),
            "refused before anything was signed or sent: this ferrata is built for LEZ v0.4.0, but the sequencer at \
             http://127.0.0.1:1/rpc runs a LEZ before v0.4.0 (it does not serve getSequencerStatus, which v0.4.0 \
             added); for the test network (LEZ v0.4.0-rc3) use the ferrata deploy/testnet/cli-rc3/build.sh builds"
        );
        assert_eq!(
            check_for("v0.4.0-rc3", NetworkLez::V040, RPC).unwrap_err().to_string(),
            "refused before anything was signed or sent: this ferrata is built for LEZ v0.4.0-rc3, but the sequencer at \
             http://127.0.0.1:1/rpc runs LEZ v0.4.0 (it serves getSequencerStatus); use the ferrata cli/v040/build.sh \
             builds"
        );
    }

    #[test]
    fn zone_answers_classify() {
        // v0.4.1 serves getZoneId (LEZ #1168): the zone every signature is bound to, as 64 hex digits.
        let zone = br#"{"jsonrpc":"2.0","id":1,"result":"a6b17f2b1c4f0e8d9a3b5c7e1f2a4d6b8c0e2f4a6b18d0c2e4f6a8b0d2c4e6f8"}"#;
        assert_eq!(classify_zone(RPC, 200, zone).unwrap(), NetworkLez::V041);
        // The same with a 0x in front; 63 or 65 hex digits are no zone id.
        let prefixed = br#"{"jsonrpc":"2.0","id":1,"result":"0xa6b17f2b1c4f0e8d9a3b5c7e1f2a4d6b8c0e2f4a6b18d0c2e4f6a8b0d2c4e6f8"}"#;
        assert_eq!(classify_zone(RPC, 200, prefixed).unwrap(), NetworkLez::V041);
        assert!(classify_zone(RPC, 200, br#"{"jsonrpc":"2.0","id":1,"result":"a6b17f2b1c4f0e8d9a3b5c7e1f2a4d6b8c0e2f4a6b18d0c2e4f6a8b0d2c4e6f"}"#).is_err());
        assert!(classify_zone(RPC, 200, br#"{"jsonrpc":"2.0","id":1,"result":"a6b17f2b1c4f0e8d9a3b5c7e1f2a4d6b8c0e2f4a6b18d0c2e4f6a8b0d2c4e6f80"}"#).is_err());
        // v0.4.0 does not.
        let v040 = br#"{"jsonrpc":"2.0","id":1,"error":{"code":-32601,"message":"Method not found"}}"#;
        assert_eq!(classify_zone(RPC, 200, v040).unwrap(), NetworkLez::V040);
        // A v0.4.1 sequencer still bootstrapping answers with its not-online error, as every method.
        let boot = br#"{"jsonrpc":"2.0","id":1,"error":{"code":-31902,"message":"Sequencer is not online yet"}}"#;
        assert_eq!(classify_zone(RPC, 200, boot).unwrap(), NetworkLez::V041);
        // Anything else names no version.
        assert!(classify_zone(RPC, 200, br#"{"jsonrpc":"2.0","id":1,"result":null}"#).is_err());
        assert!(classify_zone(RPC, 200, br#"{"jsonrpc":"2.0","id":1,"result":"not hex"}"#).is_err());
        assert!(classify_zone(RPC, 403, b"<html>Forbidden</html>").is_err());
        let other = br#"{"jsonrpc":"2.0","id":1,"error":{"code":-32603,"message":"Internal error"}}"#;
        assert!(classify_zone(RPC, 200, other).unwrap_err().to_string().contains("answered getZoneId with error -32603"));
    }

    #[test]
    fn refusals_are_exact_on_v041() {
        assert!(check_for("v0.4.1", NetworkLez::V041, RPC).is_ok());
        assert_eq!(
            check_for("v0.4.1", NetworkLez::V040, RPC).unwrap_err().to_string(),
            "refused before anything was signed or sent: this ferrata is built for LEZ v0.4.1, but the sequencer at \
             http://127.0.0.1:1/rpc runs LEZ v0.4.0 (it serves getSequencerStatus); use the ferrata cli/v040/build.sh \
             builds"
        );
        assert_eq!(
            check_for("v0.4.0", NetworkLez::V041, RPC).unwrap_err().to_string(),
            "refused before anything was signed or sent: this ferrata is built for LEZ v0.4.0, but the sequencer at \
             http://127.0.0.1:1/rpc runs LEZ v0.4.1 (it serves getZoneId, which v0.4.0 does not; LEZ #1168 bound every \
             signature to the zone it returns); build this ferrata with LEZ_TAG=v0.4.1 cli/v040/build.sh"
        );
        assert_eq!(
            check_for("v0.4.0-rc3", NetworkLez::V041, RPC).unwrap_err().to_string(),
            "refused before anything was signed or sent: this ferrata is built for LEZ v0.4.0-rc3, but the sequencer at \
             http://127.0.0.1:1/rpc runs LEZ v0.4.1 (it serves getZoneId, which v0.4.0 does not; LEZ #1168 bound every \
             signature to the zone it returns); build this ferrata with LEZ_TAG=v0.4.1 cli/v040/build.sh"
        );
    }

    #[test]
    fn built_for_follows_the_features() {
        let want = if cfg!(feature = "lez-041") {
            "v0.4.1"
        } else if cfg!(feature = "lez-040") {
            "v0.4.0"
        } else if cfg!(feature = "lez-rc3") {
            "v0.4.0-rc3"
        } else if cfg!(feature = "lez-rc2") {
            "v0.4.0-rc2"
        } else {
            "v0.4.0-rc1"
        };
        assert_eq!(BUILT_FOR, want);
    }

    /// An HTTP stand-in on loopback answering one request per call, `status` and `body` for `method`; returns its URL.
    /// The version probe asks `getSequencerStatus` first and, when the answer says v0.4.0 or newer, `getZoneId` (the
    /// two tags' tell, LEZ #1168): `answers` maps each method to its reply.
    async fn stand_in(answers: Vec<(&'static str, &'static str, &'static str)>) -> String {
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let url = format!("http://{}/rpc", listener.local_addr().unwrap());
        tokio::spawn(async move {
            for (method, status, body) in answers {
                let (mut s, _) = listener.accept().await.unwrap();
                let mut buf = vec![0u8; 4096];
                let n = s.read(&mut buf).await.unwrap();
                assert!(String::from_utf8_lossy(&buf[..n]).contains(&format!("\"method\":\"{method}\"")));
                let reply = format!(
                    "HTTP/1.1 {status}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
                    body.len()
                );
                s.write_all(reply.as_bytes()).await.unwrap();
            }
        });
        url
    }

    #[tokio::test]
    async fn probe_reads_a_sequencer_and_the_gateway() {
        let v040 = stand_in(vec![
            ("getSequencerStatus", "200 OK", r#"{"jsonrpc":"2.0","id":1,"result":{"state":"online","height":3,"isOurTurn":false}}"#),
            ("getZoneId", "200 OK", r#"{"jsonrpc":"2.0","id":1,"error":{"code":-32601,"message":"Method not found"}}"#),
        ])
        .await;
        assert_eq!(probe(&v040).await.unwrap(), NetworkLez::V040);
        let v041 = stand_in(vec![
            ("getSequencerStatus", "200 OK", r#"{"jsonrpc":"2.0","id":1,"result":{"state":"online","height":3,"isOurTurn":false}}"#),
            ("getZoneId", "200 OK", r#"{"jsonrpc":"2.0","id":1,"result":"a6b17f2b1c4f0e8d9a3b5c7e1f2a4d6b8c0e2f4a6b18d0c2e4f6a8b0d2c4e6f8"}"#),
        ])
        .await;
        assert_eq!(probe(&v041).await.unwrap(), NetworkLez::V041);
        // A v0.4.1 sequencer still bootstrapping: getSequencerStatus's not-online error says v0.4.0-or-newer,
        // getZoneId's says v0.4.1 (only it has the method).
        let boot = stand_in(vec![
            ("getSequencerStatus", "200 OK", r#"{"jsonrpc":"2.0","id":1,"error":{"code":-31902,"message":"Sequencer is not online yet"}}"#),
            ("getZoneId", "200 OK", r#"{"jsonrpc":"2.0","id":1,"error":{"code":-31902,"message":"Sequencer is not online yet"}}"#),
        ])
        .await;
        assert_eq!(probe(&boot).await.unwrap(), NetworkLez::V041);
        let gw = stand_in(vec![(
            "getSequencerStatus",
            "403 Forbidden",
            r#"{"jsonrpc":"2.0","id":1,"error":{"code":-32601,"message":"method getSequencerStatus is not served by this gateway"}}"#,
        )])
        .await;
        assert_eq!(probe(&gw).await.unwrap(), NetworkLez::BeforeV040);
        // Nothing listens: the command stops with the endpoint named.
        let closed = {
            let l = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
            format!("http://{}/rpc", l.local_addr().unwrap())
        };
        assert!(probe(&closed).await.unwrap_err().to_string().contains("does not answer"));
    }
}
