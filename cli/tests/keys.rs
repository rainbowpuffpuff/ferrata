//! `ferrata keys`: the accounts it lists, and on a LEZ v0.4.0 build each public account's initial key (LEZ #1135), as
//! LEZ v0.4.0's wallet prints it. The test network's gas-drop set-up reads the relayer account's id as the second field
//! of the first public line (deploy/testnet/host/bin/ferrata-gasdrop-setup) and, on v0.4.0, its initial key as the fifth.
//!
//!   cargo test --locked --test keys                    (an rc1 or rc3 build: no initial key)
//!   cli/v040/build.sh SRC test --test keys             (the v0.4.0 build)

use std::process::Command;

/// BIP-39's all-`abandon` test phrase: a published test value, never a wallet.
const TEST_PHRASE: &str =
    "abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about";

/// Accounts /0 and /1 of the test phrase on LEZ v0.4.0, as the web wallet derives them (lez040.js `deriveNode`,
/// `initialKey`; /0's id is the account a v0.4.0 sequencer credited in cli/results/v040-standalone-1).
const V040: [(&str, &str); 2] = [
    (
        "0xc2871cfce41a841463e12480dbad2d47ec653c5d98d766fb18296b1920501363",
        "000537b6dc1db5e86d0ef9b254ffd13856a4647cfb41a0526d50e9a43435286381",
    ),
    (
        "0xaf0b60ec10779251ac52d66cbc4ef40b12473b4801b1980a7af221eb7bc49b20",
        "00dd2dad3b22997e13b5ea54aabca9ade2dbbc48590fc960d2036ebec62f3c77d6",
    ),
];

fn keys(json: bool) -> String {
    let dir = std::path::Path::new(env!("CARGO_TARGET_TMPDIR")).join("keys-test");
    std::fs::create_dir_all(&dir).unwrap();
    let seed = dir.join("seed.txt");
    std::fs::write(&seed, TEST_PHRASE).unwrap();
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt as _;
        std::fs::set_permissions(&seed, std::fs::Permissions::from_mode(0o600)).unwrap();
    }
    let mut cmd = Command::new(env!("CARGO_BIN_EXE_ferrata"));
    cmd.arg("--seed").arg(&seed);
    if json {
        cmd.arg("--json");
    }
    let o = cmd.args(["keys", "--accounts", "2"]).env_remove("FERRATA_SEED").output().expect("ferrata runs");
    assert!(o.status.success(), "{}", String::from_utf8_lossy(&o.stderr));
    String::from_utf8(o.stdout).unwrap()
}

#[test]
fn the_report_names_each_public_account_and_on_v040_its_initial_key() {
    let out = keys(false);
    let lines: Vec<&str> = out.lines().collect();
    let at = lines.iter().position(|l| l.starts_with("LEZ public accounts")).expect("the public accounts' header");
    for (i, line) in lines[at + 1..at + 3].iter().enumerate() {
        let fields: Vec<&str> = line.split_whitespace().collect();
        assert_eq!(fields[0], format!("/{i}"), "{line}");
        assert!(fields[1].starts_with("0x") && fields[1].len() == 66, "the id is the second field: {line}");
        if cfg!(feature = "lez-040") {
            assert_eq!(fields[1], V040[i].0, "{line}");
            assert_eq!(&fields[2..], ["initial", "key", V040[i].1], "{line}");
        } else {
            assert_eq!(fields.len(), 2, "no initial key before v0.4.0: {line}");
        }
    }
    // What the gas-drop set-up runs (ferrata-gasdrop-setup `relayer_public`): the first public line's second field.
    let first = lines[at + 1].split_whitespace().nth(1).unwrap();
    assert!(first.starts_with("0x"));
}

/// On a v0.4.0 build the JSON result lists the accounts and their initial keys; an rc build's result is `{}`, as it
/// was before the port (rc behaviour unchanged).
#[test]
fn the_json_result_lists_the_accounts_and_their_initial_keys() {
    let v: serde_json::Value = serde_json::from_str(keys(true).trim()).unwrap();
    assert_eq!(v["command"], "keys");
    let r = &v["result"];
    if !cfg!(feature = "lez-040") {
        assert_eq!(*r, serde_json::json!({}), "an rc build's keys result is unchanged");
        return;
    }
    // The tag the build is for (v0.4.1 keeps v0.4.0's key tree and typed initial keys, LEZ's signing_keys.rs).
    assert_eq!(r["lez"], if cfg!(feature = "lez-041") { "v0.4.1" } else { "v0.4.0" });
    let public = r["public"].as_array().unwrap();
    assert_eq!(public.len(), 2);
    assert_eq!(r["private"].as_array().unwrap().len(), 2);
    for (i, a) in public.iter().enumerate() {
        assert_eq!(a["index"], i);
        assert_eq!(a["id"], V040[i].0);
        assert_eq!(a["initialKey"], V040[i].1);
    }
    // No secret in the JSON result.
    assert!(!r.to_string().contains("kAuth") && !r.to_string().contains("secret"));
}
