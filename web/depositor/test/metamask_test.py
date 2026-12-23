#!/usr/bin/env python3
"""web/depositor with the real MetaMask extension: the deposits MetaMask itself signs, and what it is asked.

Run it through `web/depositor/test/run.sh metamask`, which starts anvil (chain id 31337, its own accounts from another
phrase, so that the node does not hold MetaMask's key), deploys the vault, serves the page and unpacks MetaMask's release.
depositor_test.py covers the page's cases with a stand-in wallet; this one runs the few that depend on a real one:

  1  connect while the wallet is on Ethereum mainnet; the ticket is for another chain: refused, nothing sent
  2  the page asks MetaMask to switch; MetaMask asks its user; checked again by itself
  3  an ETH deposit: MetaMask shows the vault, the amount and the page's exact calldata; confirmed; the transaction's
     signature is the wallet account's; the page finds its Deposit event
  4  an ERC-20 deposit: MetaMask shows an approval of exactly the total to the vault; then the deposit
  5  the user cancels in MetaMask: said so, nothing sent
  6  (a second new wallet) MetaMask added the network on this page's own request and refuses its transactions (4100): the
     page says what to do; Connect, pressed again, makes MetaMask ask; the deposit then goes through

Environment: FERRATA_RPC, FERRATA_VAULT, FERRATA_TOKEN, FERRATA_PAGE_URL, FERRATA_RECORD_DATE as depositor_test.py;
FERRATA_METAMASK (the unpacked extension), FERRATA_METAMASK_PROFILE (a folder for the browser profiles),
FERRATA_METAMASK_RELEASE (what it is, for the record). It writes web/depositor/results/metamask-<date>.txt and three
screenshots of MetaMask's own screens beside it.
"""
import http.server
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("FERRATA_TETHER", "0x" + "00" * 20)
os.environ.setdefault("FERRATA_ACCOUNT", "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266")
import depositor_test as d  # noqa: E402  (its helpers: the JSON-RPC calls, the ticket, the page driver, the log)
from metamask import ACCOUNT, MetaMask, shown  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

CHAIN = 31337
NETWORK = {"chainId": hex(CHAIN), "chainName": "Local anvil", "rpcUrls": [d.RPC],
           "nativeCurrency": {"name": "Ether", "symbol": "ETH", "decimals": 18}}
NAME = f"chain {CHAIN} (local dev chain)"
OUT = d.RESULTS / f"metamask-{d.DATE}.txt"
PROFILES = Path(os.environ["FERRATA_METAMASK_PROFILE"])
log, check = d.log, d.check


def shot(page, name):
    path = d.RESULTS / f"metamask-{d.DATE}-{name}.png"
    page.screenshot(path=str(path))
    log(f"    screenshot: {path.name}")


class Page(d.Page):
    """The page's driver without the stand-in's own bookkeeping (there is no stand-in here)."""

    def connect(self):
        self.p.click("#connect")

    def wait_status(self, start, what):
        self.p.wait_for_function("(s) => document.getElementById('status').textContent.startsWith(s) || document.getElementById('refusal').textContent",
                                 arg=start, timeout=60_000)
        check(self.text("#status").startswith(start), what + (f" (refused: {self.refusal()[:200]})" if self.refusal() else ""))


def ask(page, method, params):
    """A request made from a page by the test itself, not waited for (MetaMask asks its user first)."""
    page.evaluate("""([m, p]) => { window.__asked = null;
      window.ethereum.request({ method: m, params: p }).then(() => { window.__asked = 'ok'; }, (e) => { window.__asked = 'error ' + e.code; }); }""", [method, params])


def signer(tx):
    """The address that signed a mined transaction, recovered by foundry's `cast` from its raw bytes."""
    raw = d.rpc("eth_getRawTransactionByHash", [tx])
    out = json.loads(subprocess.run(["cast", "decode-transaction", raw], capture_output=True, text=True, check=True).stdout)
    return out["signer"].lower(), raw


def hexes(page):
    return page.get_by_test_id("advanced-details-transaction-hex").first.inner_text().strip().lower()


def deposit_eth(mm, pg, j, label, take_shot):
    """One ETH deposit at index j through the page and MetaMask, checked on both and on the chain."""
    t = d.ticket(j, chain_id=CHAIN)
    pg.fill_ticket(t)
    pg.p.click("#check")
    pg.wait_status("checked:", f"{label}: the page accepts the ticket")
    calldata = "0x" + d.SELECTOR_DEPOSIT_ETH + d.word(0) + t["commitment"][2:] + d.word(j)
    check(calldata in pg.summary(), f"{label}: the page's summary shows the calldata")
    leaves = len(d.deposit_logs())
    pg.p.click("#senddeposit")
    note, text, button = mm.question()
    note.get_by_test_id("header-advanced-details-button").first.click()
    mm.element(note, "advanced-details-transaction-hex")
    vault = pg.p.evaluate("(a) => FerrataDepositor.toChecksumAddress(a)", d.VAULT)
    text = mm.text(note)
    check(shown(text, vault) and "0.1001" in text and "Local anvil" in text and "127.0.0.1:18646" in text,
          f"{label}: MetaMask shows the vault ({shown(text, vault)}), 0.1001 ETH, the network and the page's address")
    check(hexes(note) == calldata, f"{label}: MetaMask shows exactly the page's calldata")
    if take_shot:
        shot(note, take_shot)
    mm.confirm(button)
    pg.wait_status("done:", f"{label}: confirmed in MetaMask; the page reads its receipt")
    check(f"leaf index {leaves}" in pg.text("#result") and "match the ticket (checked)" in pg.text("#result"),
          f"{label}: the page shows leaf index {leaves}, its commitment and depositor checked")
    ev = d.deposit_logs()[leaves]
    check(ev["commitment"] == t["commitment"] and ev["depositor"] == ACCOUNT and ev["j"] == j and ev["token"] == d.ETH,
          f"{label}: the vault's Deposit event is the ticket's")
    who, raw = signer(ev["tx"])
    check(who == ACCOUNT, f"{label}: the mined transaction's signature recovers to the wallet's account")
    log(f"    deposit tx {ev['tx']}\n    raw, as MetaMask signed it: {raw}")


def main():
    chain_id = int(d.rpc("eth_chainId", []), 16)
    held = [a.lower() for a in d.rpc("eth_accounts", [])]
    log(f"# web/depositor with the real MetaMask extension, against a local anvil (chain id {chain_id})")
    log(f"# run of {d.DATE} (UTC); page web/depositor/index.html served by web/depositor/serve.py at {d.PAGE}")
    log("# " + os.environ["FERRATA_METAMASK_RELEASE"])
    log(f"# vault {d.VAULT}, test token {d.TOKEN}; the wallet: anvil's and hardhat's public test phrase, account {ACCOUNT}")
    assert chain_id == CHAIN and ACCOUNT not in held, "anvil must not hold MetaMask's key (run.sh metamask)"
    log("# the node holds no key of that account (eth_accounts): only MetaMask can sign for it")

    # A page of another origin, from which the test adds the local network to MetaMask (its built-in list has no such one).
    class Blank(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<!doctype html><title>set-up</title>")

        def log_message(self, *a):
            pass

    other = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Blank)
    threading.Thread(target=other.serve_forever, daemon=True).start()

    with sync_playwright() as p:
        mm = MetaMask(p, Path(os.environ["FERRATA_METAMASK"]), PROFILES / "one")
        mm.set_up()
        page = mm.ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(d.PAGE)
        pg = Page(page)
        log(f"# {page.evaluate('() => navigator.userAgent')}")
        version = page.evaluate("() => window.ethereum.request({ method: 'web3_clientVersion' })")
        log(f"# the wallet says it is {version}")

        log("\n(1) connect on Ethereum mainnet; the ticket is for another chain")
        pg.connect()
        note, text, button = mm.question()
        check("Connect this website with MetaMask" in text and "127.0.0.1" in text, "1: MetaMask asks its user whether this page may connect")
        shot(note, "connect")
        mm.confirm(button)
        pg.wait_status("connected", "1: connected")
        check("0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266, chain 1 (Ethereum mainnet)" in pg.text("#wnote"), "1: the page names the account and chain 1")
        side = mm.ctx.new_page()
        side.goto(f"http://127.0.0.1:{other.server_address[1]}/")
        ask(side, "wallet_addEthereumChain", [NETWORK])
        mm.confirm(mm.question()[2])
        page.bring_to_front()
        nonce = int(d.rpc("eth_getTransactionCount", [ACCOUNT, "latest"]), 16)
        pg.fill_ticket(d.ticket(0, chain_id=CHAIN))
        page.click("#check")
        d.wait_until(lambda: pg.refusal(), "the refusal")
        check("the wallet is on chain 1 (Ethereum mainnet)" in pg.refusal() and "nothing was sent" in pg.refusal(), "1: refused: the wallet is on another chain; nothing sent")

        log("\n(2) the page asks MetaMask to switch")
        check(NAME in pg.text("#switchchain"), "2: the button names the ticket's chain")
        page.click("#switchchain")
        note, text, button = mm.question()
        check("Local anvil" in text and "127.0.0.1:18646" in text, "2: MetaMask asks its user about the network for this page")
        mm.confirm(button)
        pg.wait_status("checked:", "2: switched, and the ticket checked again by itself")
        page.wait_for_timeout(1500)
        check(pg.text("#status").startswith("checked:") and NAME in pg.text("#wnote"), "2: the summary stands, and the connection line names the new chain")

        log("\n(3) an ETH deposit signed by MetaMask")
        deposit_eth(mm, pg, 0, "3", "deposit")

        log("\n(4) an ERC-20 deposit: the approval, then the deposit")
        t = d.ticket(1, chain_id=CHAIN, token=d.TOKEN)
        pg.fill_ticket(t)
        page.click("#check")
        pg.wait_status("checked:", "4: the page accepts the ticket")
        page.click("#sendapprove")
        note, text, button = mm.question()
        flat = re.sub(r"\s+", " ", text)
        check("Spending cap request" in flat and note.get_by_test_id("simulation-token-value").first.inner_text().strip() == "1.01"
              and shown(flat, page.evaluate("(a) => FerrataDepositor.toChecksumAddress(a)", d.VAULT)),
              "4: MetaMask asks for a spending cap of 1.01, exactly the total, for the vault")
        shot(note, "approve")
        mm.confirm(button)
        d.wait_until(lambda: "the approve is in block" in pg.text("#status") or pg.refusal(), "the approval's receipt")
        check(d.allowance(ACCOUNT, d.VAULT) == d.TOKEN_TOTAL, "4: the allowance on the chain is exactly the total")
        page.click("#senddeposit")
        note, text, button = mm.question()
        note.get_by_test_id("header-advanced-details-button").first.click()
        mm.element(note, "advanced-details-transaction-hex")
        want = "0x" + d.SELECTOR_DEPOSIT + d.word(int(d.TOKEN, 16)) + d.word(0) + t["commitment"][2:] + d.word(1)
        check(hexes(note) == want, "4: MetaMask shows exactly the page's calldata")
        mm.confirm(button)
        pg.wait_status("done:", "4: confirmed; the page reads its receipt")
        ev = d.deposit_logs()[1]
        check(ev["commitment"] == t["commitment"] and ev["token"] == d.TOKEN and ev["amount"] == 1_000_000 and ev["j"] == 1,
              "4: the vault's Deposit event is the ticket's, 1 TUSD at index 1")
        check(signer(ev["tx"])[0] == ACCOUNT and d.allowance(ACCOUNT, d.VAULT) == 0, "4: signed by the wallet's account; the allowance is spent to 0")
        log("    deposit tx " + ev["tx"])

        log("\n(5) the user cancels in MetaMask")
        pg.fill_ticket(d.ticket(2, chain_id=CHAIN))
        page.click("#check")
        pg.wait_status("checked:", "5: the page accepts the ticket")
        before = int(d.rpc("eth_getTransactionCount", [ACCOUNT, "latest"]), 16)
        page.click("#senddeposit")
        mm.cancel(mm.question()[2])
        d.wait_until(lambda: pg.refusal(), "the refusal")
        check("you rejected the request in the wallet (EIP-1193 code 4001)" in pg.refusal() and "nothing was sent" in pg.refusal(), "5: the page says so, and that nothing was sent")
        check(int(d.rpc("eth_getTransactionCount", [ACCOUNT, "latest"]), 16) == before == nonce + 3 and len(d.deposit_logs()) == 2,
              "5: no transaction: three in all (a deposit, an approval, a deposit)")
        check(errors == [], f"5: no script error in the page ({errors[:2]})")
        mm.close()

        log("\n(6) a new wallet; MetaMask adds the network on this page's own request, then refuses its transactions")
        mm = MetaMask(p, Path(os.environ["FERRATA_METAMASK"]), PROFILES / "two")
        mm.set_up()
        page = mm.ctx.new_page()
        page.goto(d.PAGE)
        pg = Page(page)
        pg.connect()
        mm.confirm(mm.question()[2])
        pg.wait_status("connected", "6: connected on mainnet")
        ask(page, "wallet_addEthereumChain", [NETWORK])
        mm.confirm(mm.question()[2])
        d.wait_until(lambda: NAME in pg.text("#wnote"), "the page to follow the new network")
        pg.fill_ticket(d.ticket(2, chain_id=CHAIN))
        page.click("#check")
        pg.wait_status("checked:", "6: the page accepts the ticket: MetaMask lists the account")
        page.click("#senddeposit")
        d.wait_until(lambda: pg.refusal(), "the refusal")
        check("press Connect again" in pg.refusal() and "code 4100" in pg.refusal() and "nothing was sent" in pg.refusal(),
              "6: MetaMask refuses (4100); the page says to press Connect again")
        pg.connect()
        note, text, button = mm.question()
        check("Connect this website with MetaMask" in text, "6: Connect, pressed again: MetaMask asks its user")
        mm.confirm(button)
        pg.wait_status("connected", "6: connected again")
        deposit_eth(mm, pg, 2, "6", None)
        mm.close()
    other.shutdown()

    log("\nall 6 case groups passed")
    OUT.write_text("\n".join(d.log_lines) + "\n")
    print(f"\nwrote web/depositor/results/{OUT.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
