#!/usr/bin/env python3
"""Offline tests of scripts/live-testnet041.py, on answers recorded from the public endpoints. No network.

    python3 -I scripts/test_live_testnet041.py            # the tests (standard library only)
    python3 -I scripts/test_live_testnet041.py --record   # record the answers again (reads the public endpoints)

The recorded answers (scripts/verifylib/testdata/live-testnet041/answers.json) are what the LEZ testnet, the Sepolia
JSON-RPCs and the beacon APIs answered to one refresh of the live view, with the LEZ head pinned at block 26,553 and
the block scan from block 26,540 (it holds an update's Finish and the newest ImportRoot; the private transactions'
blocks, about 239 KB each, are left out). Two bridge accounts were recorded besides: the nullifier record of the run's
first claim and the burn record of its first burn. The tests replay them, change one answer and check that it is
flagged, make endpoints dead, and send the server what it must refuse.
"""
import copy
import html.parser
import http.client
import importlib.util
import json
import sys
import threading
import time
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "scripts/verifylib/testdata/live-testnet041/answers.json"
LEZ_FROM, PINNED_HEAD = 26540, 26553
# the run's first claim (LEZ block 22,380) and first burn (block 22,443): their public records on the bridge
CLAIM_ACCOUNT = "BT8H8CX3GPT9wAPywuQMjw4jcCwgTtR3UXD7tXpdPjj2"
BURN_ACCOUNT = "3xWkevjgoioPUWj2U8W4GxNsgHrXXGeFbjnuHkdEmYEo"


def load_live():
    spec = importlib.util.spec_from_file_location("live_testnet041", ROOT / "scripts/live-testnet041.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


LIVE = load_live()


def key(url, body):
    return url + " " + json.dumps(body, sort_keys=True)


def args(**kw):
    ep = json.loads((ROOT / "scripts/pubnet-endpoints.json").read_text())["sepolia"]
    a = types.SimpleNamespace(lez=LIVE.VT.LEZ_URL, sepolia_rpc=ep["rpc"][:3], beacon=ep["beacon"][:3], cache=None,
                              lez_from=LEZ_FROM, timeout=20.0, rate=2.0)
    for k, v in kw.items():
        setattr(a, k, v)
    return a


class Replay:
    """A transport that answers from the recorded answers only; `dead` hosts do not answer; it counts its calls."""

    def __init__(self, answers: dict, dead=()):
        self.answers = answers
        self.dead = set(dead)
        self.calls = 0

    def __call__(self, url, body, timeout, tries):
        self.calls += 1
        if LIVE.host(url) in self.dead:
            raise LIVE.Unavailable(f"{url}: no answer after {tries} tries (connection refused)")
        k = key(url, body)
        if k not in self.answers:
            raise LIVE.Unavailable(f"{url}: not recorded ({k[:120]})")
        got = copy.deepcopy(self.answers[k])
        if isinstance(got, dict) and got.get("_raise") == "Answer":
            raise LIVE.Answer(got["message"])
        return got


def recorded() -> dict:
    return json.loads(FIXTURE.read_text())["answers"]


def refreshed(answers=None, dead=(), **kw):
    t = Replay(recorded() if answers is None else answers, dead)
    live = LIVE.Live(args(**kw), LIVE.Net(transport=t), LIVE.Index())
    live.refresh()
    return live, t


def model_of(live):
    return LIVE.View(live, live.ix).model()


def exit_status(m):
    return 1 if m["disagree"] else (2 if m["unanswered"] else 0)


def find(answers, pred):
    hits = [k for k, v in answers.items() if pred(k, v)]
    if len(hits) != 1:
        raise AssertionError(f"{len(hits)} recorded answers match")
    return hits[0]


class Links(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs = []  # (tag, attribute, value)

    def handle_starttag(self, tag, attrs):
        for k, v in attrs:
            if k in ("src", "href", "action", "srcset", "data", "poster", "formaction"):
                self.refs.append((tag, k, v or ""))


class TestRecordedAnswers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.live, cls.transport = refreshed()
        cls.m = model_of(cls.live)

    def test_everything_read_agrees(self):
        self.assertEqual(self.m["disagree"], [])
        self.assertEqual(self.m["unanswered"], [])
        self.assertTrue(self.m["complete"])
        self.assertEqual(exit_status(self.m), 0)
        self.assertIn("Everything read agrees.", LIVE.render_text(self.m, self.live.ix))

    def test_the_light_client(self):
        lc = self.m["sections"]["lc"]
        self.assertEqual(lc["slot"]["src"], "chain")
        self.assertGreaterEqual(lc["slot"]["v"], self.live.ix.r_slot)
        self.assertEqual(lc["updates"]["v"], 45)
        self.assertEqual(lc["last_block"]["v"]["block"], 26546)
        beacons = lc["beacons"]["v"]
        self.assertEqual(sum(1 for b in beacons if b.get("same")), 2)
        self.assertTrue(all(b["root"] == lc["root"]["v"] for b in beacons if "root" in b))

    def test_the_bridge(self):
        br = self.m["sections"]["bridge"]
        self.assertEqual(br["imported"]["v"], 20)
        self.assertEqual(br["leaves"]["v"], 20)
        deps = LIVE.per_token(br["deposits"]["v"], self.m["tokens"])
        tusd = self.live.ix.tusd
        self.assertEqual((deps[LIVE.ETH]["n"], deps[LIVE.ETH]["amount"]), (10, 19 * 10 ** 15))
        self.assertEqual((deps[tusd]["n"], deps[tusd]["amount"]), (10, 1000 * 10 ** 6))
        self.assertEqual(self.m["tokens"][tusd]["decimals"], 6)
        rel = br["releases"]["v"]
        self.assertEqual([(r["token"], r["amount"]) for r in rel], [(LIVE.ETH, 10 ** 15)] * 2)
        self.assertEqual(br["balances"]["v"]["balance"][LIVE.ETH], 17040000000000000)

    def test_the_return_leg_and_state(self):
        rt, st = self.m["sections"]["return"], self.m["sections"]["state"]
        self.assertEqual(rt["checkpoint"]["v"]["index"], 0)
        self.assertEqual(rt["checkpoint"]["v"]["burn_count"], 2)
        self.assertEqual(rt["candidates"]["v"], [])
        self.assertEqual(rt["rule"]["v"]["delta_floor"], 39660)
        self.assertEqual(st["vault_frozen"]["v"], [])
        self.assertEqual(st["lez_frozen"]["v"], [])
        self.assertEqual(st["verifier"]["v"]["selector"], LIVE.GROTH16_310)
        self.assertFalse(st["verifier"]["v"]["paused"])

    def test_each_number_names_its_source(self):
        text = LIVE.render_text(self.m, self.live.ix)
        for line in text.splitlines():
            if line.startswith("   ") and ":" in line and "[" in line:
                self.assertRegex(line, r"\[(read \d{4}-\d\d-\d\d \d\d:\d\d:\d\dZ from |from the record)")
        page = LIVE.render_fragment(self.m, self.live.ix)
        self.assertIn("nothing public links a deposit to its claim".lower(), page.lower())
        self.assertIn("that is what the design is for", page)

    def test_claim_and_burn_records_decode(self):
        live = LIVE.Live(args(), LIVE.Net(transport=Replay(recorded())), LIVE.Index())
        live.classify({CLAIM_ACCOUNT: (22380, 0.0, "2f7790e6", "private"),
                       BURN_ACCOUNT: (22443, 0.0, "89457105", "private")})
        claims, burns = live.state["lez"]["claims"]["v"], live.state["lez"]["burns"]["v"]
        self.assertEqual([(c["token"], c["amount"], c["public"]) for c in claims], [(LIVE.ETH, 10 ** 16, False)])
        self.assertEqual([(b["token"], b["amount"]) for b in burns], [(LIVE.ETH, 10 ** 15)])
        self.assertEqual(live.state["lez"]["others"]["v"], {})


class TestTheSecondVault(unittest.TestCase):
    """--vault 2: the vault of 24 December 2026, on RISC Zero's verifier 3.2.0."""

    def test_its_index_is_its_own_record(self):
        one, two = LIVE.Index(), LIVE.Index(records=LIVE.VAULTS[2])
        self.assertEqual((one.which, two.which), (1, 2))
        self.assertEqual((one.program, one.instance, one.bridge), (two.program, two.instance, two.bridge))
        self.assertNotEqual(one.vault, two.vault)
        self.assertNotEqual(one.cid, two.cid)
        self.assertEqual(two.vault, "0xd29857fbc05f5f928015219c3dd4e2ca1c485d89")
        self.assertIn("the second vault (0xd298…5d89)", LIVE.vault_title(two))
        self.assertEqual(two.r_deposits, ["0.001 ETH"])

    def test_each_way_back_is_of_its_own_vault(self):
        """The third record of --vault N is a trip through vault N: its page names that vault and not the other."""
        vaults = {n: LIVE.Index(records=r).vault for n, r in LIVE.VAULTS.items()}
        for n, names in LIVE.VAULTS.items():
            page = ROOT / names[2] / "README.md"
            if page.is_file():
                text = page.read_text().lower()
                self.assertIn(vaults[n], text, names[2])
                self.assertFalse([v for m, v in vaults.items() if m != n and f"| vault | `{v}`" in text], names[2])

    def test_from_the_record_alone(self):
        """No endpoint answers: each vault's page says what its own record says, and no more."""
        said = {}
        for n, names in LIVE.VAULTS.items():
            live = LIVE.Live(args(), LIVE.Net(transport=Replay({})), LIVE.Index(records=names))
            live.refresh()
            m = model_of(live)
            self.assertEqual(exit_status(m), 2)
            said[n] = LIVE.render_text(m, live.ix), LIVE.render_fragment(m, live.ix)
        self.assertIn("deposits on Sepolia: 1 (0.001 ETH)  [from the record (e2e/runs/testnet041-bridge-2)]", said[2][0])
        self.assertIn("this vault checks proofs with 3.2.0, which has the fix", said[2][1])
        self.assertIn("the vault checks proofs with 3.1.0", said[1][1])
        self.assertNotIn("None", said[1][0] + said[2][0])
        if not (ROOT / LIVE.VAULTS[2][2]).is_dir():
            self.assertIn("releases on Sepolia: 0  [from the record (no way back recorded yet)]", said[2][0])
            self.assertIn("no checkpoint finalised yet  [from the record (no way back recorded yet)]", said[2][0])

    def test_the_verifier_with_the_fix_is_named(self):
        live, _ = refreshed()
        m = model_of(live)
        self.assertIn("verifier 3.1.0 accepts forged receipts; docs/", LIVE.render_text(m, live.ix))
        m["sections"]["state"]["verifier"]["v"]["selector"] = LIVE.GROTH16_320
        text = LIVE.render_text(m, live.ix)
        self.assertIn("the vault's verifier: RISC Zero's Groth16 verifier 3.2.0 at 0x", text)
        self.assertIn("accepts forged receipts, 3.2.0 has the fix; LEZ v0.4.1 itself still uses 3.1.0; docs/", text)
        self.assertIn("this vault checks proofs with 3.2.0, which has the fix", LIVE.render_fragment(m, live.ix))

    def test_a_token_that_is_not_registered_on_lez(self):
        live, _ = refreshed()
        tusd = live.ix.tusd
        live.state["lez"]["gates"]["v"][tusd] = {"role": "none"}
        m = model_of(live)
        self.assertEqual((m["disagree"], m["sections"]["state"]["lez_frozen"]["v"]), ([], []))
        self.assertIn("not registered on LEZ, so not bridged: TUSD  [read ", LIVE.render_text(m, live.ix))
        self.assertIn("Not registered on LEZ, so not bridged", LIVE.render_fragment(m, live.ix))
        # with claims of it on LEZ the empty account is a fault
        live.state["lez"]["claims"]["v"] = [{"block": 1, "ts": 0.0, "tx": "t", "token": tusd, "amount": 1, "public": False}]
        self.assertIn("claims of TUSD on LEZ, but its account there holds nothing", model_of(live)["disagree"])


class TestAnotherVault(unittest.TestCase):
    """One bridge program on LEZ serves every vault: this view counts the claims, burns and imports of its own
    configuration only (24 December 2026: a second vault's claim made the first one's claims exceed its deposits)."""

    def test_its_claims_and_burns_are_counted_apart(self):
        live, _ = refreshed()
        own, live.cid = live.cid.hex(), bytes(32)  # as if this view were of a vault that has none yet
        live.classify({CLAIM_ACCOUNT: (22380, 0.0, "2f7790e6", "private"),
                       BURN_ACCOUNT: (22443, 0.0, "89457105", "private")})
        lez = live.state["lez"]
        self.assertEqual((lez["claims"]["v"], lez["burns"]["v"]), ([], []))
        self.assertEqual(lez["others"]["v"], {own: {"claim": 1, "burn": 1}})
        m = model_of(live)
        self.assertEqual(m["disagree"], [])
        said = f"configuration 0x{own[:8]}…: 1 claim, 1 burn"
        self.assertIn(f"not counted above: {said}  [read ", LIVE.render_text(m, live.ix))
        self.assertIn(f"not counted here: {said}.", LIVE.render_fragment(m, live.ix))

    def test_records_kept_without_their_configuration_are_read_again(self):
        live = LIVE.Live(args(), LIVE.Net(transport=Replay(recorded())), LIVE.Index())
        live.accounts = {CLAIM_ACCOUNT: {"role": "claim", "token": LIVE.ETH, "leaf_count": 0, "amount": 1}}
        live.classify({CLAIM_ACCOUNT: (22380, 0.0, "2f7790e6", "private"),
                       BURN_ACCOUNT: (22443, 0.0, "89457105", "private")})
        self.assertEqual([c["amount"] for c in live.state["lez"]["claims"]["v"]], [10 ** 16])

    def test_its_imports_are_not_this_vaults(self):
        live = LIVE.Live(args(lez_from=1), LIVE.Net(transport=Replay(recorded())), LIVE.Index())
        cids = {1: live.cid.hex(), 2: "0d" * 32}
        live.summary = lambda bid, raw: {
            "hash": bid, "prev": bid - 1, "hash_ok": True, "ts": 0.0, "final": False,
            "txs": [{"hash": f"tx{bid}", "outcome": "applied", "kind": "ImportRoot", "instance": False, "bridge": True,
                     "accounts": [], "config": cids[bid], "leaf_count": 20 * bid}]}
        live.lez.scan = live.lez.forget_unfinal = lambda *a: None
        live.lez.blocks = {1: b"1", 2: b"2"}
        live.read_gates = lambda: None
        live.scan(2, b"")
        self.assertEqual(live.state["lez"]["imports"]["v"], [(1, 20, "tx1")])


class TestChangedAnswers(unittest.TestCase):
    def test_a_changed_beacon_root_is_flagged(self):
        ans = recorded()
        k = find(ans, lambda k, v: k.startswith("https://lodestar-sepolia.chainsafe.io/eth/v1/beacon/headers/")
                 and "finalized" not in k)
        ans[k]["data"]["root"] = "0x" + "11" * 32
        live, _ = refreshed(ans)
        m = model_of(live)
        self.assertEqual(exit_status(m), 1)
        self.assertTrue(any("lodestar-sepolia.chainsafe.io serves root 0x1111" in d for d in m["disagree"]), m["disagree"])
        self.assertIn('role="alert"', LIVE.render_fragment(m, live.ix))
        self.assertIn("DISAGREES: lodestar-sepolia.chainsafe.io", LIVE.render_text(m, live.ix))

    def test_a_changed_deposit_count_is_flagged(self):
        ans = recorded()
        sel = "0x" + LIVE.VT.selector("nextLeafIndex()")
        k = find(ans, lambda k, v: isinstance(v, list) and sel in k and "eth_getBalance" in k)
        body = json.loads(k.split(" ", 1)[1])
        i = next(j for j, c in enumerate(body) if c["method"] == "eth_call" and c["params"][0]["data"] == sel)
        item = next(x for x in ans[k] if x["id"] == i)
        item["result"] = "0x" + (21).to_bytes(32, "big").hex()
        live, _ = refreshed(ans)
        m = model_of(live)
        self.assertEqual(exit_status(m), 1)
        self.assertIn("the vault's events hold 20 deposits; its nextLeafIndex() says 21", m["disagree"])

    def test_a_changed_verifier_is_flagged(self):
        ans = recorded()
        sel = "0x" + LIVE.VT.selector("SELECTOR()")
        k = find(ans, lambda k, v: sel in k)
        ans[k][0]["result"] = "0x" + "ab" * 4 + "00" * 28
        live, _ = refreshed(ans)
        m = model_of(live)
        self.assertIn("not 3.1.0's", LIVE.render_text(m, live.ix))


class TestDeadEndpoints(unittest.TestCase):
    def test_dead_sepolia_endpoints_are_named_and_the_record_is_marked(self):
        dead = [LIVE.host(u) for u in args().sepolia_rpc]
        live, _ = refreshed(dead=dead)
        m = model_of(live)
        self.assertEqual(exit_status(m), 2)
        self.assertTrue(any(u.startswith("sepolia: no Sepolia endpoint answered") for u in m["unanswered"]), m["unanswered"])
        br = m["sections"]["bridge"]
        for side in ("deposits", "releases"):
            self.assertEqual(br[side]["src"], "record")
        self.assertNotIn("balances", br)
        text = LIVE.render_text(m, live.ix)
        self.assertIn("deposits on Sepolia: 2 (0.01 ETH, 100 TUSD)  [from the record", text)
        page = LIVE.render_fragment(m, live.ix)
        self.assertNotIn("from ethereum-sepolia-rpc.publicnode.com", page)
        self.assertIn("never answered", page)
        for h in dead:
            self.assertIn(h, page)

    def test_a_dead_lez_endpoint(self):
        live, _ = refreshed(dead=["testnet.lez.logos.co"])
        m = model_of(live)
        self.assertEqual(exit_status(m), 2)
        lc = m["sections"]["lc"]
        self.assertEqual(lc["slot"]["src"], "record")
        self.assertNotIn("beacons", lc)
        self.assertTrue(any(u.startswith("lez:") for u in m["unanswered"]))
        self.assertTrue(any(u.startswith("beacon: not read") for u in m["unanswered"]))

    def test_one_dead_beacon_api_is_replaced_by_the_third(self):
        live, _ = refreshed(dead=["lodestar-sepolia.chainsafe.io"])
        m = model_of(live)
        rows = m["sections"]["lc"]["beacons"]["v"]
        self.assertEqual(sum(1 for b in rows if b.get("same")), 2)
        self.assertIn("lodestar-sepolia.chainsafe.io", " ".join(m["unanswered"]))
        self.assertEqual(m["disagree"], [])

    def test_an_old_value_says_so(self):
        live, _ = refreshed()
        with live.lock:
            live.state["lez"]["instance"]["at"] -= 600
        m = model_of(live)
        self.assertIn("not read again since", LIVE.render_text(m, live.ix))
        self.assertIn("not read again since", LIVE.render_fragment(m, live.ix))


class TestTwoEndpoints(unittest.TestCase):
    """verify-testnet041.py's rule for a fact read from two endpoints (`Eth.agreed`): a revert is the chain's answer, a
    trouble of one endpoint is not, and the next endpoint is asked."""

    def agreed(self, *answers):
        eth = LIVE.VT.Eth.__new__(LIVE.VT.Eth)
        eth.urls = [f"https://{i}.example" for i in range(len(answers))]
        eth.asked = []

        def one(url, method, params):
            eth.asked.append(url)
            a = answers[eth.urls.index(url)]
            if isinstance(a, Exception):
                raise a
            return a
        eth._one = one
        value, used = eth.agreed("eth_call", {}, "latest")
        return value, [eth.urls.index(u) for u in used], len(eth.asked)

    def test_the_first_two_answers(self):
        self.assertEqual(self.agreed("0x01", "0x01", "0x02"), ("0x01", [0, 1], 2))

    def test_an_endpoints_own_trouble_goes_to_the_next(self):
        a, u = LIVE.VT.Answer, LIVE.VT.Unavailable
        for trouble in (a("eth_call: internal error", -32603), a("https://0.example: HTTP 403", 403), u("no answer")):
            self.assertEqual(self.agreed(trouble, "0x01", "0x01"), ("0x01", [1, 2], 3))
            self.assertEqual(self.agreed("0x01", trouble, "0x01"), ("0x01", [0, 2], 3))

    def test_two_values_that_differ(self):
        for pair in (("0x01", "0x02"), ("0x01", LIVE.VT.Answer("eth_call: execution reverted", 3))):
            with self.assertRaisesRegex(LIVE.VT.Answer, "the endpoints disagree"):
                self.agreed(*pair, "0x01")

    def test_a_revert_worded_twice(self):
        a = LIVE.VT.Answer
        with self.assertRaisesRegex(a, "^eth_call: execution reverted: VerificationFailed"):
            self.agreed(a("eth_call: execution reverted: VerificationFailed()", 3), a("eth_call: VM execution error.", -32015))

    def test_no_endpoint_with_an_answer_of_the_chains(self):
        """Two endpoints in trouble are no refusal by the verifier: the check of a changed seal must not pass on them."""
        with self.assertRaisesRegex(LIVE.VT.Unavailable, "internal error.*HTTP 403"):
            self.agreed(LIVE.VT.Answer("eth_call: internal error", -32603), LIVE.VT.Answer("https://1.example: HTTP 403", 403))


class TestServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.live, cls.transport = refreshed()
        cls.srv, cls.port = LIVE.serve(LIVE.View(cls.live, cls.live.ix), 0)
        cls.thread = threading.Thread(target=cls.srv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def ask(self, method="GET", target="/", host=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.putrequest(method, target, skip_host=True, skip_accept_encoding=True)
        c.putheader("Host", host if host is not None else f"127.0.0.1:{self.port}")
        c.endheaders()
        r = c.getresponse()
        body = r.read()
        c.close()
        return r.status, dict(r.getheaders()), body

    def test_binds_loopback_only(self):
        self.assertEqual(self.srv.server_address[0], "127.0.0.1")

    def test_the_fixed_paths(self):
        for path, ctype in (("/", "text/html"), ("/fragment", "text/html"), ("/app.css", "text/css"),
                            ("/app.js", "text/javascript"), ("/facts.json", "application/json")):
            status, head, body = self.ask(target=path)
            self.assertEqual(status, 200, path)
            self.assertTrue(head["Content-Type"].startswith(ctype), path)
            self.assertEqual(head["Content-Security-Policy"], LIVE.CSP)
            self.assertEqual(head["X-Content-Type-Options"], "nosniff")
            self.assertEqual(head["Cache-Control"], "no-store")
        self.assertEqual(self.ask(host=f"localhost:{self.port}")[0], 200)

    def test_the_policy_is_strict(self):
        csp = LIVE.CSP
        self.assertIn("default-src 'none'", csp)
        self.assertIn("script-src 'self'", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertNotIn("unsafe", csp)
        self.assertNotIn("http", csp)

    def test_other_hosts_are_refused(self):
        for h in ("evil.example", f"evil.example:{self.port}", f"127.0.0.1:{self.port + 1}", "", f"[::1]:{self.port}"):
            self.assertEqual(self.ask(host=h)[0], 421, h)

    def test_other_methods_are_refused(self):
        for method in ("POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD", "TRACE"):
            status, head, _ = self.ask(method=method)
            self.assertEqual(status, 405, method)
            self.assertEqual(head.get("Allow"), "GET")

    def test_other_paths_and_relays_are_refused(self):
        before = self.transport.calls
        for target in ("/?x=1", "/fragment?url=https://example.org/", "/facts.json/", "/index.html", "//evil.example/",
                       "/../scripts/live-testnet041.py", "http://testnet.lez.logos.co/", "/rpc", "/proxy?u=x",
                       "https://ethereum-sepolia-rpc.publicnode.com/"):
            self.assertEqual(self.ask(target=target)[0], 404, target)
        for _ in range(3):
            self.ask(target="/")
            self.ask(target="/fragment")
            self.ask(target="/facts.json")
        self.assertEqual(self.transport.calls, before, "a page request made the server read a chain")

    def test_the_page_loads_nothing_from_outside(self):
        _s, _h, body = self.ask(target="/")
        p = Links()
        p.feed(body.decode())
        self.assertIn(("link", "href", "/app.css"), p.refs)
        self.assertIn(("script", "src", "/app.js"), p.refs)
        for tag, attr, value in p.refs:
            if value.startswith(("/", "#")) and not value.startswith("//"):
                continue
            self.assertEqual((tag, attr), ("a", "href"), value)
            self.assertTrue(value.startswith(("https://sepolia.etherscan.io/", "https://github.com/")), value)
        for asset in (LIVE.CSS, LIVE.JS):
            self.assertNotIn("http", asset.replace("'/fragment'", ""))
            self.assertNotIn("url(", asset)
        self.assertNotIn("<img", body.decode())
        self.assertNotIn("<iframe", body.decode())

    def test_the_page_is_readable_without_script(self):
        _s, _h, body = self.ask(target="/")
        page = body.decode()
        self.assertIn('<main id="live"', page)
        self.assertIn("1. The light client", page)
        self.assertIn('lang="en"', page)
        self.assertIn('name="viewport"', page)
        self.assertIn("prefers-color-scheme: dark", LIVE.CSS)
        self.assertIn("max-width: 760px", LIVE.CSS)


def record():
    """One refresh against the public endpoints with the LEZ head pinned, and the two bridge accounts; saved."""
    LIVE.VT.PACE = LIVE.LockedPacer(2.0)
    answers = {}

    def transport(url, body, timeout, tries):
        if isinstance(body, dict) and body.get("method") == "getLastBlockId":
            out = {"jsonrpc": "2.0", "id": 1, "result": PINNED_HEAD}
        else:
            try:
                out = LIVE.http_transport(url, body, timeout, tries)
            except LIVE.Answer as e:
                out = {"_raise": "Answer", "message": str(e)}
                answers[key(url, body)] = out
                raise
        answers[key(url, body)] = out
        return out

    live = LIVE.Live(args(), LIVE.Net(transport=transport), LIVE.Index())
    live.refresh()
    m = LIVE.View(live, live.ix).model()
    live.accounts = {}
    live.classify({CLAIM_ACCOUNT: (22380, 0.0, "2f7790e6", "private"), BURN_ACCOUNT: (22443, 0.0, "89457105", "private")})
    # every beacon API's answers, so that a test can make one dead and see the next one asked
    slot = m["sections"]["lc"]["slot"]["v"]
    for u in live.a.beacon:
        for path in (f"/eth/v1/beacon/headers/{slot}", "/eth/v1/beacon/headers/finalized"):
            try:
                live.net.get(f"{u.rstrip('/')}{path}")
            except (LIVE.Unavailable, LIVE.Answer):
                pass
    sys.stdout.write(LIVE.render_text(m, live.ix))
    FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    FIXTURE.write_text(json.dumps({
        "about": "Answers of the public endpoints to one refresh of scripts/live-testnet041.py, recorded by "
                 "`python3 -I scripts/test_live_testnet041.py --record`; the LEZ head pinned at "
                 f"{PINNED_HEAD}, the block scan from {LEZ_FROM}; plus the run's first claim and burn records.",
        "recorded_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "answers": answers}, indent=0) + "\n")
    print(f"{len(answers)} answers, {FIXTURE.stat().st_size:,} bytes: {FIXTURE.relative_to(ROOT)}")
    return 0 if not m["disagree"] and not m["unanswered"] else 1


if __name__ == "__main__":
    if sys.argv[1:] == ["--record"]:
        sys.exit(record())
    unittest.main()
