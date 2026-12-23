//! `ferrata_attestor_module`: `ferrata_attestor` (checkpoint/attestor) as a Logos Core module (prototype).
//!
//! Rust-first, as the builder's Rust template: the trait below is the module's contract. The builder
//! derives the `.lidl` from it (`codegen.rust.trait` in metadata.json) and generates the scaffold
//! included below. Each method takes and returns one JSON string; the work is done by the
//! `ferrata-attestor-calls` crate (`calls/`), which runs and is tested without the scaffold.
//! `start` runs the attestor's loop in a thread of the module (the daemon a sequencer runs beside its
//! node); `status` reads it; `stop`, or the host unloading the module, ends it. With `lez` `lez_core` the loop reads
//! the operator's LEZ node through Logos Core's `lez_core` module (the call installed below). `collector_start` runs a
//! second loop, the collector of a rule (A) vault: it answers what `ferrata_relayer_module` asks for with the
//! checkpoint program's input.

use std::panic::{catch_unwind, AssertUnwindSafe};

use ferrata_attestor_calls::{Collector, Daemon};

/// The module's methods. The trait's name is the module's name in PascalCase.
pub trait FerrataAttestorModule: Send + 'static {
    /// The module's version and the attestor it was built from, as JSON.
    fn version(&mut self) -> String;

    /// A 32-byte attestation key written to a new file (`out`; `seed_label` only for devnet keys); its public key.
    fn keygen(&mut self, request: String) -> String;

    /// The public key of a 32-byte secret key file. JSON in and out (modules/README.md).
    fn pubkey(&mut self, request: String) -> String;

    /// The deployment (chain, vault, configuration, channel) a checkpoint_b input serves. JSON in and out.
    fn deployment(&mut self, request: String) -> String;

    /// The channel key's one certificate of an attestation key for a deployment. JSON in and out.
    fn certify(&mut self, request: String) -> String;

    /// The node's final tier as the attestor checks it: tip, key set, blocks per signer. JSON in and out.
    fn tier(&mut self, request: String) -> String;

    /// Read the node's final tier, check it and sign its tip (final-tier message v2). JSON in and out.
    fn attest(&mut self, request: String) -> String;

    /// Check published attestations: certificate and signature over the live key set. JSON in and out.
    fn verify(&mut self, request: String) -> String;

    /// The collector: t of n valid attestations into a checkpoint_b input, the rule run natively. JSON in and out.
    fn collect(&mut self, request: String) -> String;

    /// An input with exactly the given attestations, unchecked (one the program must refuse). JSON in and out.
    fn assemble(&mut self, request: String) -> String;

    /// Devnet set-up: a checkpoint_b input over final blocks from the node's answers. JSON in and out.
    fn base(&mut self, request: String) -> String;

    /// Start the attestor's loop: ask the node, check, sign, publish, every poll; replies at once. JSON in and out.
    fn start(&mut self, request: String) -> String;

    /// The loop's rounds, what each did, and the last attestation, as JSON.
    fn status(&mut self) -> String;

    /// Stop the loop after the round in hand; its final status, or at once (`stopping`) when its rounds call
    /// `lez_core`, as JSON.
    fn stop(&mut self) -> String;

    /// Start rule (A)'s collector: the relayer's requests answered with the checkpoint program's input, a job in its
    /// inbox (LEZ v0.4.x builds); replies at once. JSON in and out.
    fn collector_start(&mut self, request: String) -> String;

    /// The collector's rounds, what each did, and the last job it made, as JSON.
    fn collector_status(&mut self) -> String;

    /// Stop the collector after the round in hand; replies at once, `collector_status` gives the end, as JSON.
    fn collector_stop(&mut self) -> String;

    /// Called once the module is wired to the host.
    fn on_context_ready(&mut self, _ctx: &RustModuleContext) {}
}

// The builder injects the generated scaffold here: `install`, `logos_install!`, `RustModuleContext`.
include!(concat!(env!("CARGO_MANIFEST_DIR"), "/generated/provider_gen.rs"));

/// Another Logos Core module's method, called by name through the SDK (`PluginProxy::call_json_with_timeout`, what a
/// generated client does inside), as `ferrata_relayer_module` calls `lez_core`: with `lez` `lez_core` the attestor
/// reads its LEZ node so. `lez_core` is not a declared dependency (the attestor runs without it on the JSON-RPC path).
fn module_call(
    module: &str,
    method: &str,
    args: &serde_json::Value,
    timeout: std::time::Duration,
) -> Result<String, String> {
    let v = logos_rust_sdk::LogosModuleSDK::new()
        .plugin(module)
        .call_json_with_timeout(method, args, timeout)
        .map_err(|e| format!("{module}.{method} did not answer: {e:?}"))?;
    Ok(match v {
        serde_json::Value::String(s) => s,
        other => other.to_string(),
    })
}

#[derive(Default)]
struct FerrataAttestor {
    daemon: std::sync::Mutex<Option<Daemon>>,
    collector: std::sync::Mutex<Option<Collector>>,
}

/// A panic must not cross into the host: report it as JSON instead.
fn guarded(method: &str, f: impl FnOnce() -> String) -> String {
    catch_unwind(AssertUnwindSafe(f)).unwrap_or_else(|_| {
        serde_json::json!({ "verdict": "error", "error": format!("{method} panicked") }).to_string()
    })
}

impl FerrataAttestor {
    fn with_daemon(&self, f: impl FnOnce(&mut Option<Daemon>) -> String) -> String {
        let mut slot = self.daemon.lock().unwrap_or_else(|p| p.into_inner());
        f(&mut slot)
    }

    fn with_collector(&self, f: impl FnOnce(&mut Option<Collector>) -> String) -> String {
        let mut slot = self.collector.lock().unwrap_or_else(|p| p.into_inner());
        f(&mut slot)
    }
}

impl FerrataAttestorModule for FerrataAttestor {
    fn version(&mut self) -> String {
        guarded("version", ferrata_attestor_calls::version)
    }

    fn keygen(&mut self, request: String) -> String {
        guarded("keygen", || ferrata_attestor_calls::keygen(&request))
    }

    fn pubkey(&mut self, request: String) -> String {
        guarded("pubkey", || ferrata_attestor_calls::pubkey(&request))
    }

    fn deployment(&mut self, request: String) -> String {
        guarded("deployment", || ferrata_attestor_calls::deployment(&request))
    }

    fn certify(&mut self, request: String) -> String {
        guarded("certify", || ferrata_attestor_calls::certify(&request))
    }

    fn tier(&mut self, request: String) -> String {
        guarded("tier", || ferrata_attestor_calls::tier(&request))
    }

    fn attest(&mut self, request: String) -> String {
        guarded("attest", || ferrata_attestor_calls::attest(&request))
    }

    fn verify(&mut self, request: String) -> String {
        guarded("verify", || ferrata_attestor_calls::verify(&request))
    }

    fn collect(&mut self, request: String) -> String {
        guarded("collect", || ferrata_attestor_calls::collect(&request))
    }

    fn assemble(&mut self, request: String) -> String {
        guarded("assemble", || ferrata_attestor_calls::assemble(&request))
    }

    fn base(&mut self, request: String) -> String {
        guarded("base", || ferrata_attestor_calls::base(&request))
    }

    fn start(&mut self, request: String) -> String {
        guarded("start", || {
            self.with_daemon(|slot| {
                if slot.as_ref().is_some_and(Daemon::running) {
                    return serde_json::json!({ "verdict": "refused", "error": "the attestor's loop is running: stop it first" })
                        .to_string();
                }
                match Daemon::start(&request) {
                    Ok(d) => {
                        let status = d.status();
                        *slot = Some(d);
                        serde_json::json!({ "verdict": "started",
                            "status": serde_json::from_str::<serde_json::Value>(&status).unwrap_or_default() })
                        .to_string()
                    }
                    Err(reply) => reply,
                }
            })
        })
    }

    fn status(&mut self) -> String {
        guarded("status", || {
            self.with_daemon(|slot| match slot {
                Some(d) => d.status(),
                None => serde_json::json!({ "verdict": "ok", "running": false, "rounds": 0 }).to_string(),
            })
        })
    }

    fn stop(&mut self) -> String {
        guarded("stop", || {
            self.with_daemon(|slot| match slot {
                Some(d) => d.stop(),
                None => serde_json::json!({ "verdict": "ok", "running": false, "rounds": 0 }).to_string(),
            })
        })
    }

    fn collector_start(&mut self, request: String) -> String {
        guarded("collector_start", || {
            self.with_collector(|slot| {
                if slot.as_ref().is_some_and(Collector::running) {
                    return serde_json::json!({ "verdict": "refused", "error": "the collector is running: stop it first" })
                        .to_string();
                }
                match Collector::start(&request) {
                    Ok(c) => {
                        let status = c.status();
                        *slot = Some(c);
                        serde_json::json!({ "verdict": "started",
                            "status": serde_json::from_str::<serde_json::Value>(&status).unwrap_or_default() })
                        .to_string()
                    }
                    Err(reply) => reply,
                }
            })
        })
    }

    fn collector_status(&mut self) -> String {
        guarded("collector_status", || {
            self.with_collector(|slot| match slot {
                Some(c) => c.status(),
                None => serde_json::json!({ "verdict": "ok", "running": false, "rounds": 0 }).to_string(),
            })
        })
    }

    fn collector_stop(&mut self) -> String {
        guarded("collector_stop", || {
            self.with_collector(|slot| match slot {
                Some(c) => c.stop(),
                None => serde_json::json!({ "verdict": "ok", "running": false, "rounds": 0 }).to_string(),
            })
        })
    }
}

/// Asked before the host unloads the module: its loops stop first, after the round in hand. Their end is awaited on
/// another thread, then reported with `unload_finished` (`Asynchronous`, within the host's grace period): the round
/// may call `lez_core`, and that call is served on the thread that asks here.
impl logos_rust_sdk::AboutToUnload for FerrataAttestor {
    fn about_to_unload(&self) -> logos_rust_sdk::Shutdown {
        let handles = catch_unwind(AssertUnwindSafe(|| {
            let mut daemon = self.daemon.lock().unwrap_or_else(|p| p.into_inner());
            let mut collector = self.collector.lock().unwrap_or_else(|p| p.into_inner());
            let daemon = daemon.as_mut().and_then(Daemon::stop_for_unload);
            daemon.into_iter().chain(collector.as_mut().and_then(Collector::stop_for_unload)).collect::<Vec<_>>()
        }))
        .unwrap_or_default();
        if handles.is_empty() {
            return logos_rust_sdk::Shutdown::Synchronous;
        }
        let waiter = std::thread::Builder::new().name("ferrata-attestor-unload".into()).spawn(move || {
            for h in handles {
                let _ = h.join();
            }
            logos_rust_sdk::unload_finished();
        });
        match waiter {
            Ok(_) => logos_rust_sdk::Shutdown::Asynchronous,
            Err(_) => logos_rust_sdk::Shutdown::Synchronous,
        }
    }
}

#[no_mangle]
pub extern "Rust" fn logos_module_install() {
    ferrata_attestor_calls::set_module_call(module_call);
    logos_install!(FerrataAttestor);
}
