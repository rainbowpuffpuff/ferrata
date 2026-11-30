#!/usr/bin/env python3
"""ferrata-status on attest-monitor's status file (python3 -I deploy/testnet/tests/test_status_attest.py).

An independent review of the integrated monitor (30 November 2026), M5: attest-monitor wrote its status file only after
a poll that read the instance, so a monitor that could not read it (the account gone, its state no longer decoding), or
that stopped or hung, left its last healthy status in place, and ferrata-status kept sending that status's low lag,
which held AttestationLagAlarm off. attest-monitor now rewrites the file at every poll (status ok or unreadable,
written_s, last_success_s); ferrata-status's monitor_freshness turns a status that is missing, older than its limit, or
unreadable for longer than the limit into a critical alarm (counted in AlarmsCritical, which StatusCriticalAlarm pages
on) and sends the lag only from a fresh status that read the instance.

The statuses below are SYNTHETIC, in attest-monitor's format, judged at a fixed clock. The last test runs the script's
main() on a scratch directory with every outside call replaced: the sequencer and node calls fail, and the CloudWatch
call is recorded instead of run (no aws command is ever started).
"""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import unittest
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
TESTNET = os.path.dirname(HERE)

NOW = 1_764_480_000.0
LIMIT = 900


def module(name):
    path = os.path.join(TESTNET, "host", "bin", name)
    loader = importlib.machinery.SourceFileLoader(name.replace("-", "_"), path)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    m = importlib.util.module_from_spec(spec)
    loader.exec_module(m)
    return m


def critical(alarms):
    return [a["what"] for a in alarms if a["level"] == "critical"]


def healthy(written, lag=768):
    return {"status": "ok", "written_s": written, "last_success_s": written, "status_age_s": 0, "lag_s": lag,
            "divergence": "confirmed", "alerts": []}


class Freshness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.status = module("ferrata-status")

    def judge(self, mon, mtime=None):
        return self.status.monitor_freshness(mon, mtime, NOW, LIMIT)

    def test_a_fresh_healthy_status_gives_its_lag_and_no_alarm(self):
        self.assertEqual(self.judge(healthy(NOW - 60)), ([], 768))
        self.assertEqual(self.judge(healthy(NOW - LIMIT)), ([], 768), "at the limit: still fresh")

    def test_a_healthy_status_older_than_the_limit_is_critical_and_gives_no_lag(self):
        for written in (NOW - LIMIT - 1, NOW - 86_400):
            alarms, lag = self.judge(healthy(written))
            self.assertEqual((critical(alarms), lag), (["attest-monitor-stale"], None), written)

    def test_a_status_written_before_written_s_is_aged_by_its_file_time(self):
        old = {"lag_s": 768, "divergence": "confirmed", "alerts": []}  # rewritten only after a read of the instance
        self.assertEqual(self.judge(old, mtime=NOW - 30), ([], 768))
        alarms, lag = self.judge(old, mtime=NOW - LIMIT - 60)
        self.assertEqual((critical(alarms), lag), (["attest-monitor-stale"], None))
        self.assertEqual(critical(self.judge(old, mtime=None)[0]), ["attest-monitor-stale"], "no time at all")

    def test_an_unreadable_instance_is_critical_past_the_limit_and_never_gives_a_lag(self):
        mon = {"status": "unreadable", "error_class": "absent", "error": "absent: no instance at the account",
               "written_s": NOW - 10, "last_success_s": NOW - 300, "status_age_s": 290,
               "alerts": [{"level": "warn", "kind": "instance-unreadable"}], "lag_s": 768}
        self.assertEqual(self.judge(mon), ([], None), "within the limit: the monitor's own warning is listed; no lag")
        mon["last_success_s"] = NOW - LIMIT - 1
        alarms, lag = self.judge(mon)
        self.assertEqual((critical(alarms), lag), (["attest-monitor-unreadable"], None))
        self.assertIn("absent", alarms[0]["detail"])
        mon["last_success_s"] = None  # no read of the instance since the monitor started
        self.assertEqual(critical(self.judge(mon)[0]), ["attest-monitor-unreadable"])

    def test_a_missing_or_unparsable_status_is_critical(self):
        for mon in (None, [], "status"):
            alarms, lag = self.judge(mon)
            self.assertEqual((critical(alarms), lag), (["attest-monitor-status-unreadable"], None), repr(mon))


class Main(unittest.TestCase):
    """The script's main() on a scratch tree: what reaches status.json and the CloudWatch call."""

    def run_main(self, mon, mtime=None):
        status = module("ferrata-status")
        d = tempfile.mkdtemp(prefix="ferrata-status-test-")
        self.addCleanup(shutil.rmtree, d, True)
        status.WWW, status.STATE, status.DATA = os.path.join(d, "www"), os.path.join(d, "state"), d
        status.PHASE = os.path.join(status.STATE, "sequencer-phase.json")
        status.MONITOR, status.NOW, status.MONITOR_MAX_AGE_S = os.path.join(d, "monitor-status.json"), NOW, LIMIT
        status.TOPUP_LOG, status.ATTEST_DIR = os.path.join(d, "topup.log"), os.path.join(d, "attest")
        if mon is not None:
            with open(status.MONITOR, "w") as f:
                json.dump(mon, f)
            if mtime is not None:
                os.utime(status.MONITOR, (mtime, mtime))

        def down(*_a, **_k):
            raise OSError("not reachable in this test")

        calls = []
        fake_aws = os.path.join(d, "aws")
        open(fake_aws, "w").close()  # only its existence is checked; subprocess.run is replaced below
        saved = (urllib.request.urlopen, subprocess.run, status.shutil.which)
        urllib.request.urlopen, status.rpc = down, down
        subprocess.run = lambda args, **_k: calls.append(list(args))
        status.shutil.which = lambda _name: fake_aws
        try:
            status.main()
        finally:
            urllib.request.urlopen, subprocess.run, status.shutil.which = saved
        with open(os.path.join(status.WWW, "status.json")) as f:
            st = json.load(f)
        self.assertEqual(len(calls), 1)
        metrics = {m.split(",")[0].removeprefix("MetricName="): m for m in calls[0] if m.startswith("MetricName=")}
        return st, metrics

    def test_a_stale_healthy_status_raises_a_critical_alarm_and_sends_no_lag(self):
        st, metrics = self.run_main(healthy(NOW - 2 * LIMIT), mtime=NOW - 2 * LIMIT)
        self.assertIn("attest-monitor-stale", critical(st["alarms"]), st["alarms"])
        self.assertNotIn("AttestationLagSeconds", metrics, "an old status's lag must not reach CloudWatch")
        self.assertIn("AlarmsCritical", metrics)

    def test_a_fresh_healthy_status_sends_its_lag_and_no_monitor_alarm(self):
        st, metrics = self.run_main(healthy(NOW - 60), mtime=NOW - 60)
        self.assertFalse([a for a in st["alarms"] if a["what"].startswith("attest-monitor")], st["alarms"])
        self.assertEqual(metrics["AttestationLagSeconds"], "MetricName=AttestationLagSeconds,Value=768,Unit=Seconds")

    def test_an_unreadable_instance_past_the_limit_and_a_missing_status_are_critical(self):
        mon = {"status": "unreadable", "error_class": "decode", "error": "decode: the state is not hex",
               "written_s": NOW - 5, "last_success_s": NOW - LIMIT - 300, "status_age_s": LIMIT + 295,
               "alerts": [{"level": "warn", "kind": "instance-unreadable"},
                          {"level": "critical", "kind": "instance-diverged", "slot": 11549664}]}
        st, metrics = self.run_main(mon, mtime=NOW - 5)
        got = critical(st["alarms"])
        self.assertIn("attest-monitor-unreadable", got)
        self.assertIn("attest-monitor:instance-diverged", got, "a fraud record stays counted while unreadable")
        self.assertNotIn("AttestationLagSeconds", metrics)
        st, metrics = self.run_main(None)
        self.assertIn("attest-monitor-status-unreadable", critical(st["alarms"]))
        self.assertNotIn("AttestationLagSeconds", metrics)


if __name__ == "__main__":
    unittest.main(verbosity=1)
