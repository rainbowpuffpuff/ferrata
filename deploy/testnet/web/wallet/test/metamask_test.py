"""The Bridge tab's deposits with the real MetaMask extension (run by metamask.sh; MetaMask itself is driven by
web/depositor/test/metamask.py, through its own screens).

A new MetaMask is on Ethereum mainnet and does not know the test's network, so the page has it add that network: the path
on which MetaMask 13.61.1 leaves the page without an account (4100) until its permission is asked for once more. Then an
ETH deposit and an ERC-20 deposit (approval of exactly the total, then the deposit), each compared with what MetaMask
shows before it signs, with C recomputed here from the LEZ phrase, with the vault's event, and by the signature of the
mined transaction; a refusal in MetaMask; and Connect pressed once more.

Environment: MM_EXT (the unpacked release), MM_PROFILE (a folder for the browser's profile), MM_RELEASE (what it is, for
the record), WALLET_URL, WALLET_ANVIL, WALLET_VAULT, WALLET_TOKEN, WALLET_OUT (record.json and three screenshots)."""
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(REPO / "web" / "depositor" / "test"))
from metamask import ACCOUNT, MetaMask, shown  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

URL, ANVIL, OUT = os.environ["WALLET_URL"], os.environ["WALLET_ANVIL"], Path(os.environ["WALLET_OUT"])
VAULT, TOKEN = os.environ["WALLET_VAULT"], os.environ["WALLET_TOKEN"]
CHAIN = 31337
B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
checks, asked = [], []


def check(name, ok, detail=""):
    checks.append({"check": name, "ok": bool(ok), "detail": str(detail)[:400]})
    print(("PASS " if ok else "FAIL ") + name + (f" -- {str(detail)[:200]}" if detail else ""), flush=True)


def eth(method, *params):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    with urllib.request.urlopen(urllib.request.Request(ANVIL, data=body, headers={"Content-Type": "application/json"}), timeout=20) as r:
        reply = json.loads(r.read())
    assert "error" not in reply, reply
    return reply["result"]


def b58decode(s):
    n = 0
    for ch in s:
        n = n * 58 + B58.index(ch)
    return n.to_bytes(32, "big")


def expected_c(words, j, dest32):
    """The ferrata tool's commitment for a public account, recomputed from the phrase with the standard library."""
    seed64 = hashlib.pbkdf2_hmac("sha512", " ".join(words).encode(), b"mnemonic", 2048)
    hs = lambda k, m: hmac.new(k, m, hashlib.sha256).digest()  # noqa: E731
    k_auth = hs(hs(seed64, b"ferrata/bridge-seed/v1"), b"ferrata/auth/v1")
    s = hs(k_auth, b"ferrata/s/v1" + CHAIN.to_bytes(32, "big") + bytes.fromhex(VAULT[2:]) + bytes.fromhex(ACCOUNT[2:]) + j.to_bytes(8, "big"))
    return hashlib.sha256(b"ferrata/C/v1" + s + bytes([2]) + dest32).hexdigest()


def signer(tx):
    raw = eth("eth_getRawTransactionByHash", tx)
    return json.loads(subprocess.run(["cast", "decode-transaction", raw], capture_output=True, text=True, check=True).stdout)["signer"].lower()


def nonce():
    return int(eth("eth_getTransactionCount", ACCOUNT, "latest"), 16)


def answer(mm, what, yes=True, look=None):
    """MetaMask's open question: its text kept for the record, `look` run on its page, then confirmed or cancelled."""
    note, text, button = mm.question()
    asked.append({"on": what, "asked": " / ".join(x.strip() for x in text.splitlines() if x.strip())[:220]})
    seen = look(note) if look else None
    (mm.confirm if yes else mm.cancel)(button)
    return text, seen


def details(mm, shot=None):
    """Opens a transaction's advanced details in MetaMask: (the whole screen's text, its calldata)."""
    def look(note):
        note.get_by_test_id("header-advanced-details-button").first.click()
        data = mm.element(note, "advanced-details-transaction-hex").inner_text().strip().lower()
        if shot:
            note.screenshot(path=str(OUT / shot))
        return mm.text(note), data
    return look


class Bridge:
    """The page's Bridge tab."""

    def __init__(self, page):
        self.p = page

    def el(self, testid):
        return self.p.locator(f"[data-testid={testid}]")

    def text(self, testid):
        return self.el(testid).inner_text().strip()

    def until(self, testid, pattern, timeout=60):
        self.p.wait_for_function("([t, p]) => new RegExp(p).test(document.querySelector(`[data-testid=${t}]`).textContent)",
                                 arg=[testid, pattern], timeout=timeout * 1000)
        return self.text(testid)

    def review(self):
        """Review pressed: the summary's rows, or the page's refusal."""
        self.el("bridge-review").click()
        self.p.wait_for_function("() => /Calldata/.test(document.querySelector('[data-testid=bridge-summary]').textContent) "
                                 "|| document.querySelector('[data-testid=bridge-out]').classList.contains('bad')", timeout=60000)
        names = self.el("bridge-summary").locator("dt").all_inner_texts()
        rows = dict(zip([n.strip() for n in names], [v.strip() for v in self.el("bridge-summary").locator("dd").all_inner_texts()]))
        assert rows, "the review was refused: " + self.text("bridge-out")
        return rows


def steps(mm):
    page = mm.ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(URL)
    page.click("#go-create")
    words = [w.strip() for w in page.locator("#mnemonic-words li").all_text_contents()]
    page.check("#saved-words")
    page.fill("#create-pass", "metamask test passphrase")
    page.fill("#create-pass2", "metamask test passphrase")
    page.click("#create-go")
    page.wait_for_selector("#v-main:not([hidden])", timeout=30000)
    dest = b58decode(page.locator("#home-id").inner_text().strip())
    page.goto(URL + "#bridge")
    check("the wallet in the page is MetaMask itself", str(page.evaluate("() => window.ethereum.request({ method: 'web3_clientVersion' })")).startswith("MetaMask/"),
          page.evaluate("() => window.ethereum.request({ method: 'web3_clientVersion' })"))
    check("the node holds no key of MetaMask's account", ACCOUNT not in [a.lower() for a in eth("eth_accounts")])
    b = Bridge(page)

    # Connect, on a network MetaMask does not know: three questions.
    b.el("bridge-connect").click()
    text, _ = answer(mm, "Connect", look=lambda n: n.screenshot(path=str(OUT / "1-connect.png")))
    check("MetaMask asks whether this page may connect", "Connect this website with MetaMask" in text and "127.0.0.1" in text)
    text, _ = answer(mm, "Connect: the network")
    check("MetaMask asks whether to add the vault's network", "Local anvil" in text and "127.0.0.1:18645" in text)
    text, _ = answer(mm, "Connect: the account on that network")
    check("MetaMask asks once more, for the account on the network just added", "Connect this website with MetaMask" in text)
    status = b.until("bridge-status", "Connected|chain \\d+")
    check("connected, on the vault's chain", re.search(r"Connected 0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266 on chain 31337; your next deposit index j = 0", status), status)

    # ETH.
    page.select_option("[data-testid=bridge-kind]", "public")
    start = nonce()
    rows = b.review()
    c0 = expected_c(words, 0, dest)
    check("the review's C is the ferrata tool's for this phrase, account and index", rows["Commitment C"] == "0x" + c0, rows["Commitment C"])
    b.el("bridge-go").click()
    _, (text, data) = answer(mm, "the ETH deposit", look=details(mm, "2-deposit.png"))
    vault = page.evaluate("async (a) => (await import('./eth.js')).toChecksumAddress(a)", VAULT)
    check("MetaMask shows the vault, 0.1001 ETH and the network", shown(text, vault) and "0.1001" in text and "Local anvil" in text, shown(text, vault))
    check("MetaMask shows exactly the reviewed calldata, C in it", data == rows["Calldata"].lower() and c0 in data, data)
    out = b.until("bridge-out", "Deposited|failed|rror|not allowed|declined", 120)
    check("MetaMask signed it, and the page checked the mined Deposit event", out.startswith("Deposited: leaf 0"), out)
    tx = re.search(r"0x[0-9a-f]{64}", out).group(0)
    check("the mined transaction's signature is MetaMask's account's", signer(tx) == ACCOUNT, tx)

    # The ERC-20: an approval of exactly the total, then the deposit.
    page.select_option("[data-testid=bridge-asset]", "1")
    b.until("bridge-status", "TUSD balance|refuses|chain \\d+, not")
    rows = b.review()
    c1 = expected_c(words, 1, dest)
    check("the token's review: C for index 1, and a separate approval of exactly the total", rows["Commitment C"] == "0x" + c1 and "exactly 1.01 TUSD" in rows["Approval"], rows["Approval"])
    b.el("bridge-go").click()
    def cap(note):
        note.screenshot(path=str(OUT / "3-approval.png"))
        return note.get_by_test_id("simulation-token-value").first.inner_text().strip()
    text, value = answer(mm, "the approval", look=cap)
    check("MetaMask asks for a spending cap of exactly the total, for the vault", "Spending cap request" in text and value == "1.01" and shown(text, vault), value)
    _, (text, data) = answer(mm, "the token deposit", look=details(mm))
    check("MetaMask shows exactly the reviewed calldata, C in it", data == rows["Calldata"].lower() and c1 in data)
    out = b.until("bridge-out", "Deposited|failed|rror|not allowed|declined", 120)
    check("MetaMask signed both, and the page checked the mined Deposit event", out.startswith("Deposited: leaf 1"), out)
    tx = re.search(r"0x[0-9a-f]{64}", out).group(0)
    check("the mined transaction's signature is MetaMask's account's", signer(tx) == ACCOUNT, tx)
    logs = eth("eth_getLogs", {"address": VAULT, "fromBlock": "0x0", "toBlock": "latest"})
    check("the vault logged both commitments for that account", [sum(1 for x in logs if c in x["data"] and x["topics"][1][-40:] == ACCOUNT[2:]) for c in (c0, c1)] == [1, 1])

    # Declined in MetaMask: nothing is sent.
    page.select_option("[data-testid=bridge-asset]", "0")
    b.until("bridge-status", "index j = 2")
    b.review()
    b.el("bridge-go").click()
    answer(mm, "a deposit declined", yes=False)
    out = b.until("bridge-out", "declined|Deposited|rror")
    check("declined in MetaMask: the page says so", out == "You declined it in your browser wallet, so it was not sent.", out)
    check("three transactions in all: a deposit, an approval, a deposit", nonce() - start == 3, nonce() - start)

    # Connect once more asks MetaMask's user again.
    b.el("bridge-connect").click()
    text, _ = answer(mm, "Connect, once more")
    check("Connect pressed once more: MetaMask asks its user again", "Connect this website with MetaMask" in text)
    page.wait_for_timeout(1500)
    check("still connected", "Connected 0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266 on chain 31337" in b.text("bridge-status") and b.text("bridge-out") == "", b.text("bridge-status"))
    check("no script error in the page", errors == [], errors[:2])


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as p:
            mm = MetaMask(p, Path(os.environ["MM_EXT"]), Path(os.environ["MM_PROFILE"]))
            try:
                mm.set_up()
                steps(mm)
            finally:
                mm.close()
    except Exception as e:  # noqa: BLE001
        check("the run completed without an unexpected error", False, repr(e)[:400])
    failed = sum(not c["ok"] for c in checks)
    rec = {"metamask": os.environ["MM_RELEASE"], "chain": f"a local anvil, chain id {CHAIN}", "passed": len(checks) - failed, "failed": failed,
           "metamask_asked": asked, "checks": checks}
    (OUT / "record.json").write_text(json.dumps(rec, indent=1) + "\n")
    print(f"{rec['passed']} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
