//! `ferrata lez-version` against loopback stand-ins of a LEZ v0.4.0 sequencer, a v0.4.1 one, an earlier one and the
//! test network's gateway (src/lezver.rs): the tag this binary is built for, the network's, and the exact refusal
//! every sending command gives on a mismatch (v0.4.1 is told by `getZoneId`, LEZ #1168). Nothing leaves 127.0.0.1.
//!
//!   cargo test --locked --test lez_version                         (an rc1 or rc3 build)
//!   cli/v040/build.sh SRC test --test lez_version                  (the v0.4.0 build)
//!   LEZ_TAG=v0.4.1 cli/v040/build.sh SRC test --test lez_version  (the v0.4.1 build)

use std::io::{Read as _, Write as _};
use std::process::Command;

/// A loopback HTTP stand-in answering every request with `status` and `body`, in a thread; its URL.
fn stand_in(status: &'static str, body: &'static str) -> String {
    stand_in_where(move |_| (status.to_string(), body.to_string()))
}

/// A loopback HTTP stand-in answering each JSON-RPC `method` with what `answer` says, in a thread; its URL. The version
/// probe asks `getSequencerStatus` first and, on a v0.4.0-family answer, `getZoneId` (v0.4.1 has it, v0.4.0 does not).
fn stand_in_where(answer: impl Fn(&str) -> (String, String) + Send + 'static) -> String {
    let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
    let url = format!("http://{}/rpc", listener.local_addr().unwrap());
    std::thread::spawn(move || {
        for stream in listener.incoming() {
            let Ok(mut s) = stream else { continue };
            let mut buf = [0u8; 8192];
            let Ok(n) = s.read(&mut buf) else { continue };
            let method = std::str::from_utf8(&buf[..n])
                .ok()
                .and_then(|r| r.split("\"method\":\"").nth(1))
                .and_then(|r| r.split('"').next())
                .unwrap_or("")
                .to_string();
            let (status, body) = answer(&method);
            let reply = format!(
                "HTTP/1.1 {status}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
                body.len()
            );
            let _ = s.write_all(reply.as_bytes());
        }
    });
    url
}

/// A LEZ v0.4.0 sequencer: getSequencerStatus online, getZoneId method-not-found (LEZ #1168 added it in v0.4.1).
fn v040() -> String {
    stand_in_where(|method| {
        (
            "200 OK".to_string(),
            if method == "getZoneId" { RC3.to_string() } else { V040.to_string() },
        )
    })
}

/// A LEZ v0.4.1 sequencer: getSequencerStatus online, getZoneId answering the zone (LEZ #1168).
fn v041() -> String {
    stand_in_where(|method| {
        let body = if method == "getZoneId" {
            r#"{"jsonrpc":"2.0","id":1,"result":"a6b17f2b1c4f0e8d9a3b5c7e1f2a4d6b8c0e2f4a6b18d0c2e4f6a8b0d2c4e6f8"}"#.to_string()
        } else {
            V040.to_string()
        };
        ("200 OK".to_string(), body)
    })
}

fn lez_version(url: &str) -> (i32, String, String) {
    let o = Command::new(env!("CARGO_BIN_EXE_ferrata"))
        .args(["--sequencer", url, "lez-version"])
        .env_remove("FERRATA_SEQUENCER")
        // A stray zone pin (v0.4.1's FERRATA_ZONE_ID, checked with the version) would change what this reads.
        .env_remove("FERRATA_ZONE_ID")
        .output()
        .expect("ferrata runs");
    (
        o.status.code().unwrap_or(-1),
        String::from_utf8_lossy(&o.stdout).into(),
        String::from_utf8_lossy(&o.stderr).into(),
    )
}

/// The `ferrata-relayer` binary cargo built for this test (it has no required features, so every build of this test
/// has it). `CARGO_BIN_EXE_ferrata-relayer` does not reach rustc where `/bin/sh` is dash (GitHub's Ubuntu runners):
/// this tree's rustc wrapper `scripts/guest-rustc` is a `/bin/sh` script, and dash drops variables whose names hold a
/// `-`. The binary is then found beside the test's own (`target/<profile>/deps/..`), as `relayer_fork.rs` finds it.
fn relayer_bin() -> std::path::PathBuf {
    if let Some(p) = option_env!("CARGO_BIN_EXE_ferrata-relayer") {
        return p.into();
    }
    let exe = std::env::current_exe().expect("the test binary's path");
    let bin = exe.parent().and_then(std::path::Path::parent).expect("target/<profile>").join("ferrata-relayer");
    assert!(bin.is_file(), "cargo builds ferrata-relayer with this test, but it is not at {}", bin.display());
    bin
}

const V040: &str = r#"{"jsonrpc":"2.0","id":1,"result":{"state":"online","height":12,"isOurTurn":true}}"#;
const RC3: &str = r#"{"jsonrpc":"2.0","id":1,"error":{"code":-32601,"message":"Method not found"}}"#;
const GATEWAY: &str = r#"{"jsonrpc":"2.0","id":1,"error":{"code":-32601,"message":"method getSequencerStatus is not served by this gateway"}}"#;

/// A LEZ v0.4.0-rc3 sequencer: getSequencerStatus method-not-found, no second probe.
fn rc3() -> String {
    stand_in("200 OK", RC3)
}

/// The test network's gateway in front of an rc3 sequencer (HTTP 403, error -32601).
fn gateway() -> String {
    stand_in("403 Forbidden", GATEWAY)
}

/// The LEZ tag this build is for, as `ferrata lez-version` names it.
fn built_for() -> &'static str {
    if cfg!(feature = "lez-041") {
        "v0.4.1"
    } else if cfg!(feature = "lez-040") {
        "v0.4.0"
    } else if cfg!(feature = "lez-rc3") {
        "v0.4.0-rc3"
    } else {
        "v0.4.0-rc1"
    }
}

#[test]
fn the_network_and_the_build_must_match() {
    let built = built_for();
    for (url, network) in [(v040(), "v0.4.0"), (v041(), "v0.4.1"), (rc3(), "before v0.4.0"), (gateway(), "before v0.4.0")] {
        let (code, out, err) = lez_version(&url);
        assert!(out.contains(&format!("this ferrata: LEZ {built}")), "{out}{err}");
        // An rc1 or rc3 build matches any LEZ before v0.4.0 (the probe does not tell the release candidates apart).
        let same = built == network || (network == "before v0.4.0" && built.starts_with("v0.4.0-rc"));
        if same {
            assert_eq!(code, 0, "{out}{err}");
            assert!(out.contains("match: this ferrata may sign and send there"), "{out}");
        } else {
            assert_eq!(code, 1, "{out}{err}");
            let refusal = if network == "v0.4.0" {
                format!(
                    "refused before anything was signed or sent: this ferrata is built for LEZ {built}, but the sequencer \
                     at {url} runs LEZ v0.4.0 (it serves getSequencerStatus); use the ferrata cli/v040/build.sh builds"
                )
            } else if network == "v0.4.1" {
                format!(
                    "refused before anything was signed or sent: this ferrata is built for LEZ {built}, but the sequencer \
                     at {url} runs LEZ v0.4.1 (it serves getZoneId, which v0.4.0 does not; LEZ #1168 bound every \
                     signature to the zone it returns); build this ferrata with LEZ_TAG=v0.4.1 cli/v040/build.sh"
                )
            } else {
                format!(
                    "refused before anything was signed or sent: this ferrata is built for LEZ {built}, but the sequencer \
                     at {url} runs a LEZ before v0.4.0 (it does not serve getSequencerStatus, which v0.4.0 added); for \
                     the test network (LEZ v0.4.0-rc3) use the ferrata deploy/testnet/cli-rc3/build.sh builds"
                )
            };
            assert!(err.contains(&refusal), "expected the exact refusal, got: {err}");
        }
    }
}

#[test]
fn an_unknown_answer_stops_without_a_verdict() {
    let url = stand_in("502 Bad Gateway", "<html>bad gateway</html>");
    let (code, _, err) = lez_version(&url);
    assert_eq!(code, 1);
    assert!(err.contains("answered getSequencerStatus with HTTP 502 and no JSON-RPC reply"), "{err}");
}

fn deposit(sequencer: Option<&str>) -> (i32, String) {
    let mut cmd = Command::new(env!("CARGO_BIN_EXE_ferrata"));
    if let Some(url) = sequencer {
        cmd.args(["--sequencer", url]);
    }
    // The Ethereum RPC is a closed port and there is no seed: the version check must stop the deposit before either.
    let o = cmd
        .args(["--eth-rpc", "http://127.0.0.1:9", "deposit", "--denomination", "1", "--kind", "public"])
        .args(["--i-accept-public-account", "--send", "--yes"])
        .env_remove("FERRATA_SEQUENCER")
        .env_remove("FERRATA_ZONE_ID")
        .env_remove("FERRATA_SEED")
        .output()
        .expect("ferrata runs");
    (o.status.code().unwrap_or(-1), String::from_utf8_lossy(&o.stderr).into())
}

/// A deposit commits to a LEZ account of this build's key tree (LEZ v0.4.0 changed how a public account id is made):
/// the network's LEZ is read before the seed, the Ethereum side or a signature.
#[test]
fn a_deposit_checks_the_network_first() {
    let built = built_for();
    // The other generation's network, whatever this build is for.
    let other = match built {
        "v0.4.0" => v041(),
        _ => v040(),
    };
    let (code, err) = deposit(Some(other.as_str()));
    assert_eq!(code, 1, "{err}");
    let refusal = if built == "v0.4.0" {
        // A v0.4.0 build meets v0.4.1's getZoneId (LEZ #1168).
        format!(
            "refused before anything was signed or sent: this ferrata is built for LEZ {built}, but the sequencer at \
             {other} runs LEZ v0.4.1 (it serves getZoneId, which v0.4.0 does not; LEZ #1168 bound every signature to \
             the zone it returns); build this ferrata with LEZ_TAG=v0.4.1 cli/v040/build.sh"
        )
    } else {
        format!(
            "refused before anything was signed or sent: this ferrata is built for LEZ {built}, but the sequencer at \
             {other} runs LEZ v0.4.0 (it serves getSequencerStatus); use the ferrata cli/v040/build.sh builds"
        )
    };
    assert!(err.contains(&refusal), "expected the exact refusal, got: {err}");

    // The matching network: past the check, the deposit stops at its first own need (the seed), not at the version.
    let same = match built {
        "v0.4.0" => v040(),
        "v0.4.1" => v041(),
        _ => gateway(),
    };
    let (code, err) = deposit(Some(same.as_str()));
    assert_ne!(code, 0);
    assert!(!err.contains("refused before anything was signed or sent") && err.contains("--seed"), "{err}");

    // No sequencer: a v0.4.0 or v0.4.1 build sends no deposit; an rc build deposits as before (here: stops at the seed).
    let (code, err) = deposit(None);
    assert_ne!(code, 0);
    if matches!(built, "v0.4.0" | "v0.4.1") {
        assert!(
            err.contains(&format!(
                "refused before anything was signed or sent: a deposit commits to a LEZ account of this ferrata's key \
                 tree, which LEZ v0.4.0 changed, so this ferrata (built for LEZ {built}) reads the network's LEZ \
                 version first: pass --sequencer (or FERRATA_SEQUENCER) with the zone's sequencer RPC"
            )),
            "{err}"
        );
    } else {
        assert!(!err.contains("refused before anything was signed or sent") && err.contains("--seed"), "{err}");
    }
}

/// `ferrata-relayer --sequencer` reads the network's LEZ before its Ethereum side starts or its LEZ wallet opens: on the
/// other generation's network it stops with the refusal while its Ethereum endpoint is a closed port; on its own
/// generation's it gets past the check and stops at that port instead.
#[test]
fn the_relayer_reads_the_network_before_ethereum() {
    let built = built_for();
    let dir = std::path::Path::new(env!("CARGO_TARGET_TMPDIR")).join("relayer-lez-version");
    std::fs::create_dir_all(&dir).unwrap();
    let bin = relayer_bin();
    let relayer = |sequencer: &str| {
        let o = Command::new(&bin)
            .args(["--eth-rpc", "http://127.0.0.1:9", "--vault", "0x0000000000000000000000000000000000000001"])
            // The pin C-8 requires comes first in the daemon; without it the run stops before the LEZ check.
            .args(["--chain-id", "31337"])
            .args(["--unlocked", "0x0000000000000000000000000000000000000002", "--startup-wait", "0"])
            .arg("--state")
            .arg(dir.join("state"))
            .args(["--sequencer", sequencer, "--seed"])
            .arg(dir.join("no-seed.txt"))
            .arg("--lez-wallet")
            .arg(dir.join("no-wallet"))
            .arg("--lez-password-file")
            .arg(dir.join("no-password"))
            .args(["--bridge-account", &"00".repeat(32), "status"])
            .env_remove("FERRATA_SEQUENCER")
            .env_remove("FERRATA_ZONE_ID")
            .env_remove("FERRATA_ETH_RPC")
            .output()
            .expect("ferrata-relayer runs");
        (o.status.code().unwrap_or(-1), String::from_utf8_lossy(&o.stderr).into_owned())
    };
    let other = if matches!(built, "v0.4.0" | "v0.4.1") { rc3() } else { v040() };
    let (code, err) = relayer(&other);
    assert_eq!(code, 1, "{err}");
    let refusal = if matches!(built, "v0.4.0" | "v0.4.1") {
        format!(
            "refused before anything was signed or sent: this ferrata is built for LEZ {built}, but the sequencer at \
             {other} runs a LEZ before v0.4.0 (it does not serve getSequencerStatus, which v0.4.0 added); for the \
             test network (LEZ v0.4.0-rc3) use the ferrata deploy/testnet/cli-rc3/build.sh builds"
        )
    } else {
        format!(
            "refused before anything was signed or sent: this ferrata is built for LEZ {built}, but the sequencer at \
             {other} runs LEZ v0.4.0 (it serves getSequencerStatus); use the ferrata cli/v040/build.sh builds"
        )
    };
    assert!(err.contains(&refusal), "expected the exact refusal before any Ethereum read, got: {err}");

    let same = match built {
        "v0.4.0" => v040(),
        "v0.4.1" => v041(),
        _ => gateway(),
    };
    let (code, err) = relayer(&same);
    assert_ne!(code, 0);
    assert!(!err.contains("refused before anything was signed or sent"), "past the check on its own generation: {err}");
}
