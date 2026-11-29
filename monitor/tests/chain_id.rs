//! C-8: a monitor configured for one chain must not sign through an endpoint serving another.

use std::{
    net::TcpListener,
    process::{Child, Command, Stdio},
    time::Duration,
};

use alloy::{primitives::Address, signers::local::PrivateKeySigner};
use ferrata_monitor::chain::Chain;

struct Anvil(Child);
impl Drop for Anvil {
    fn drop(&mut self) {
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}

fn anvil() -> Option<(Anvil, String)> {
    let port = TcpListener::bind("127.0.0.1:0").ok()?.local_addr().ok()?.port();
    let child = Command::new("anvil")
        .args(["--port", &port.to_string(), "--chain-id", "31337", "--silent"])
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .ok()?;
    let guard = Anvil(child);
    for _ in 0..100 {
        if std::net::TcpStream::connect(("127.0.0.1", port)).is_ok() {
            return Some((guard, format!("http://127.0.0.1:{port}")));
        }
        std::thread::sleep(Duration::from_millis(50));
    }
    None
}

#[tokio::test]
async fn a_wrong_chain_is_refused_inside_the_send_path() {
    let Some((_anvil, url)) = anvil() else {
        eprintln!("anvil is not on PATH: test not run");
        return;
    };
    // Address zero deliberately has no vault code. Reaching eth_call would therefore obscure this
    // test's expected error: send() must check eth_chainId before its simulation and signature.
    let chain = Chain::connect(&url, Address::ZERO, 31338, Some(PrivateKeySigner::random())).unwrap();
    let error = chain.pause().await.expect_err("the wrong chain was accepted").to_string();
    assert!(error.contains("serves chain 31337, not the configured chain 31338"), "{error}");
    assert!(error.contains("refusing to sign or send"), "{error}");
}
