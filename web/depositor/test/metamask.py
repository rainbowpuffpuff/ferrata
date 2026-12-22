"""The real MetaMask extension in Playwright's Chromium, for metamask_test.py: set up, and its questions answered.

A new browser profile each time, headless; the wallet is imported from the public test phrase of anvil and hardhat (never
a real wallet's), biometrics skipped, usage data off. Every name but 127.0.0.1 is unresolvable (--host-resolver-rules), so
neither the browser nor MetaMask reaches anything outside this machine.

MetaMask asks in its side panel, which Playwright does not see; the same question, with the same buttons, opens in a tab at
notification.html, and it is read and answered there. MetaMask's own pages forbid page.evaluate (LavaMoat's scuttling), so
they are driven by locators, by the data-testid names of MetaMask's own end-to-end tests.
"""
import re
import shutil
import time
from pathlib import Path

PHRASE = "test test test test test test test test test test test junk"
ACCOUNT = "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266"  # the phrase's first account
PASSWORD = "ferrata-local-test"
CONFIRM = ("confirm-btn", "confirm-footer-button", "page-container-footer-next")
CANCEL = {"confirm-btn": "cancel-btn", "confirm-footer-button": "confirm-footer-cancel-button",
          "page-container-footer-next": "page-container-footer-cancel"}


def shown(text, address):
    """How MetaMask's screen shows `address`: whole, or shortened to its first and last digits (at least ten in all, each
    the address's); None when it shows it neither way."""
    if address in text:
        return address
    for m in re.finditer(r"(0x[0-9a-fA-F]+)(?:…|\.\.\.)([0-9a-fA-F]+)", text):
        if address.startswith(m.group(1)) and address.endswith(m.group(2)) and len(m.group(1)) - 2 + len(m.group(2)) >= 10:
            return m.group(0)
    return None


class MetaMask:
    def __init__(self, playwright, extension: Path, profile: Path):
        if profile.exists():
            shutil.rmtree(profile)
        self.ctx = playwright.chromium.launch_persistent_context(
            str(profile), channel="chromium", headless=True, viewport={"width": 1200, "height": 900}, locale="en-US",
            args=[f"--disable-extensions-except={extension}", f"--load-extension={extension}",
                  "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1"])
        self.base = self.note = None
        deadline = time.time() + 60
        while self.base is None:
            assert time.time() < deadline, "MetaMask's service worker did not start"
            for w in self.ctx.service_workers:
                if w.url.startswith("chrome-extension://"):
                    self.base = "/".join(w.url.split("/")[:3])
            self.wait(300)

    def wait(self, ms):
        """Wait with Playwright's own loop running (time.sleep would hold its events back)."""
        (self.ctx.pages[0] if self.ctx.pages else self.ctx.new_page()).wait_for_timeout(ms)

    def element(self, page, testid, timeout=20.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                loc = page.get_by_test_id(testid)
                if loc.count() and loc.first.is_visible():
                    return loc.first
            except Exception:  # the page is being replaced
                pass
            page.wait_for_timeout(150)
        raise AssertionError(f"MetaMask: {testid} did not show at {page.url}: {self.text(page)[:300]!r}")

    def text(self, page):
        try:
            return page.locator("#app-content").inner_text(timeout=3000)
        except Exception as e:
            return f"<{e}>"

    def set_up(self):
        """MetaMask's own first-run screens: import the phrase, a password, no biometrics, no usage data."""
        page = None
        deadline = time.time() + 40
        while page is None:
            assert time.time() < deadline, "MetaMask did not open its first-run page"
            page = next((p for p in self.ctx.pages if "home.html" in p.url), None)
            self.wait(300)
        self.element(page, "onboarding-import-wallet", 40).click()
        self.element(page, "onboarding-import-with-srp-button").click()
        box = self.element(page, "srp-input-import__srp-note")
        box.click()
        box.press_sequentially(PHRASE, delay=12)
        self.element(page, "import-srp-confirm").click()
        self.element(page, "create-password-new-input").fill(PASSWORD)
        self.element(page, "create-password-confirm-input").fill(PASSWORD)
        self.element(page, "create-password-terms").click()
        self.element(page, "create-password-submit").click()
        self.element(page, "passkey-maybe-later-button", 60).click()
        usage = self.element(page, "metametrics-checkbox", 40)
        if usage.locator("input").first.is_checked():
            usage.click()
        assert not usage.locator("input").first.is_checked(), "MetaMask: the usage-data box did not turn off"
        assert not self.element(page, "metametrics-data-collection-checkbox").locator("input").first.is_checked()
        self.element(page, "metametrics-i-agree").click()
        self.element(page, "onboarding-complete-done", 60).click()  # "Open wallet": only now is the set-up finished
        self.wait(2500)

    def question(self, timeout=30.0):
        """The question MetaMask has open: (its page, its text, its confirm button's test id). The tab closes itself while
        nothing is asked; it is opened again until `timeout` seconds have passed."""
        deadline, last = time.time() + timeout, ""
        while time.time() < deadline:
            try:
                if self.note is None or self.note.is_closed():
                    self.note = self.ctx.new_page()
                    self.note.set_viewport_size({"width": 400, "height": 760})
                    self.note.goto(self.base + "/notification.html")
                for b in CONFIRM:
                    loc = self.note.get_by_test_id(b)
                    if loc.count() and loc.first.is_visible() and loc.first.is_enabled():
                        self.note.wait_for_timeout(800)  # the amounts and fees fill in
                        return self.note, self.text(self.note), b
                last = self.text(self.note)
                self.note.wait_for_timeout(200)
            except Exception as e:
                last = str(e)[:200]
                self.wait(300)
        raise AssertionError(f"MetaMask asked nothing within {timeout:.0f} s (last: {last[:300]!r})")

    def _press(self, testid):
        self.note.get_by_test_id(testid).first.click()
        self.wait(1200)
        if not self.note.is_closed():
            self.note.close()

    def confirm(self, button):
        self._press(button)

    def cancel(self, button):
        self._press(CANCEL[button])

    def close(self):
        self.ctx.close()
