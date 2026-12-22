"""deploy_core.py's --dry deployment (what `deploy_sepolia.py --dry` runs in its container) on an anvil fork of a Sepolia
endpoint, the fork left running afterwards so that a rehearsal continues on the vault it deployed
(script/fork-rehearsal-v040-f1.sh).

    python3 -I script/fork_deploy.py --params P.json --freeze-authority 0x.. --watchers 0x.. --expect-vault 0x.. \
        --deployer 0x.. --rpc URL --port N --name NAME --logs DIR --record OUT.json --pid-file FILE --fund-wei W

Everything is deploy_core.py's, unchanged and in its order, as deploy_sepolia.py --dry calls it: Run.check() against the
endpoint itself (chain 11155111, the deployer's latest and pending nonces, the programs, lezConfig and its hash, the
freeze authority and watchers, the vault's predicted address, no code there), then Run.attempt(dry=True) (its anvil fork
of the endpoint with its own arguments, five blocks behind the head; the deployer impersonated; script/deploy.sh with
FERRATA_VAULT_CONTRACT from the rule (B) program and FERRATA_UNLOCKED=1; its nonce and record checks), Run.read_back()
and Run.verify_list(). Two things differ, both made here and printed:
  - deploy_core.py stops its fork when the attempt ends; here that anvil runs in a session of its own and is left
    running (its pid in --pid-file) when the deployment completed, and the rehearsal stops it (on any failure this
    tool stops it itself);
  - the deployer's balance on the fork is set to --fund-wei before deploy.sh runs (--dry keeps the deployer's real
    balance; the rehearsal's deployer, the recorded zone's keyless deployer, holds no Sepolia ETH).
The record DeployVault wrote (the attempt deletes its own copy) is written to --record. deploy_core.py deploys on
http://127.0.0.1:<--port> (its fork_port); nothing is sent to --rpc, which is only read.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import signal
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import deploy_core as core  # noqa: E402  (vault/script/deploy_core.py, the code deploy_sepolia.py runs)


class _KeptFork:
    """The fork's process as deploy_core.py holds it: its kill() and wait() at the attempt's end leave it running."""

    def __init__(self, proc: subprocess.Popen):
        self.proc = proc

    def kill(self) -> None:
        pass

    def wait(self, timeout: float | None = None) -> int | None:
        return None

    def poll(self) -> int | None:
        return self.proc.poll()


def _stop_fork(proc: subprocess.Popen | None, pid_file: pathlib.Path) -> None:
    """The kept fork's process group stopped (TERM, then KILL after 10 s) and its pid file removed: on any failure."""
    if proc is not None and proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
            proc.wait(timeout=10)
        except (ProcessLookupError, subprocess.TimeoutExpired):
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait(timeout=10)
    pid_file.unlink(missing_ok=True)


class _Subprocess:
    """deploy_core.py's `subprocess`: the real module, but for the one anvil a dry attempt starts (see the docstring)."""

    def __init__(self, port: int, pid_file: pathlib.Path, deployer: str, fund_wei: int):
        self.port, self.pid_file, self.deployer, self.fund_wei = port, pid_file, deployer, fund_wei
        self.started: subprocess.Popen | None = None

    def __getattr__(self, name: str):
        return getattr(subprocess, name)

    def Popen(self, args, **kw):  # noqa: N802 (subprocess's name)
        if not args or os.path.basename(str(args[0])) != "anvil":
            return subprocess.Popen(args, **kw)
        if self.started is not None:
            raise core.Stop("a second fork: this rehearsal keeps exactly one")
        if "--port" not in args or str(args[args.index("--port") + 1]) != str(self.port):
            raise core.Stop(f"deploy_core.py's fork is not on port {self.port}: {args}")
        kw["start_new_session"] = True
        self.started = subprocess.Popen(args, **kw)
        self.pid_file.write_text(f"{self.started.pid}\n")
        url = f"http://127.0.0.1:{self.port}"
        for _ in range(240):
            if subprocess.run(["cast", "chain-id", "--rpc-url", url], capture_output=True, env=core.base_env()).returncode == 0:
                break
            time.sleep(0.5)
        else:
            raise core.Stop("the fork did not start")
        core._sh(["cast", "rpc", "--rpc-url", url, "anvil_setBalance", self.deployer, hex(self.fund_wei)])
        at = args[args.index("--fork-block-number") + 1] if "--fork-block-number" in args else "?"
        print(f"(rehearsal) deploy_core.py's fork of the endpoint at block {at}, on 127.0.0.1:{self.port}, kept running "
              f"after the attempt (pid {self.started.pid}); the deployer's balance on it set to {self.fund_wei} wei",
              flush=True)
        return _KeptFork(self.started)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    for k in ("params", "freeze-authority", "watchers", "expect-vault", "deployer", "rpc", "name", "logs", "record",
              "pid-file"):
        ap.add_argument(f"--{k}", required=True)
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--fund-wei", type=int, required=True)
    ap.add_argument("--delta", type=int, default=0)
    ap.add_argument("--verifier", default="3.2.0", choices=sorted(core.VERIFIERS),
                    help="3.1.0 only to replay recorded 3.1.0 proofs on the fork (that verifier accepts forged ones)")
    a = ap.parse_args()
    vault_dir = str(HERE.parent)
    if pathlib.Path(vault_dir, "deployments", f"{a.name}.json").exists():
        print(f"STOP: deployments/{a.name}.json exists: a rehearsal starts from no record", flush=True)
        return 1
    shim = _Subprocess(a.port, pathlib.Path(a.pid_file), a.deployer, a.fund_wei)
    core.subprocess = shim
    args = {"params": json.loads(pathlib.Path(a.params).read_text()), "freeze_authority": a.freeze_authority,
            "watchers": a.watchers, "expect_vault": a.expect_vault, "name": a.name, "delta": a.delta, "verifier": a.verifier,
            "deployer": a.deployer, "rpc": a.rpc}
    print("DRY RUN: checks, then the deployment on an anvil fork of Sepolia; nothing is sent", flush=True)
    ok = False
    try:
        r = core.Run(args, a.rpc, a.deployer, None, vault_dir=vault_dir, logs_root=a.logs, deployer=a.deployer,
                     fork_port=a.port)
        r.check()
        rec = r.attempt(True, "--dry")
        r.verify_list(rec)
        if shim.started is None or shim.started.poll() is not None:
            raise core.Stop("the fork deploy_core.py deployed on is not running")
        pathlib.Path(a.record).write_text(json.dumps(rec, indent=2) + "\n")
        ok = True
        return 0
    except core.Stop as e:
        print(f"STOP: {e}", flush=True)
        return 1
    finally:
        if not ok:   # only a deployment that completed keeps its fork
            _stop_fork(shim.started, shim.pid_file)


if __name__ == "__main__":
    sys.exit(main())
