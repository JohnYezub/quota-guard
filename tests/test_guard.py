import concurrent.futures
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "quota-guard" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import quota_check as q
import checkpoint as c


def payload(short=20, long=25):
    return {"ordinaryUsageAllowed": True, "accountId": "account-test",
            "rateLimits": {"limitId": "codex", "primary": {
                "usedPercent": short, "windowDurationMins": 300, "resetsAt": 2000},
                "secondary": {"usedPercent": long, "windowDurationMins": 10080, "resetsAt": 3000}}}


def evaluate(p, **kwargs):
    return q.evaluate(p, **{"now": 1000, "parallel_agents": 1,
                             "expected_account": "account-test", **kwargs})


class QuotaTests(unittest.TestCase):
    def test_normal(self):
        r = evaluate(payload())
        self.assertEqual(r["status"], "normal")
        self.assertEqual(r["minimum_remaining_percent"], 75)
        self.assertTrue(r["eligible_for_production_preflight"])

    def test_swapped_windows(self):
        p = payload()
        b = p["rateLimits"]
        b["primary"], b["secondary"] = b["secondary"], b["primary"]
        r = evaluate(p)
        self.assertEqual(r["windows"]["codex/five_hour"]["remaining_percent"], 80)
        self.assertEqual(r["windows"]["codex/weekly"]["remaining_percent"], 75)

    def test_thresholds(self):
        for used, state in [(50, "normal"), (51, "conservative"), (75, "conservative"),
                            (76, "finish_only"), (90, "finish_only"), (91, "safe_stop"), (110, "safe_stop")]:
            with self.subTest(used=used):
                self.assertEqual(evaluate(payload(used, 0))["status"], state)

    def test_parallel(self):
        self.assertEqual(evaluate(payload(40, 45), parallel_agents=3)["status"], "conservative")
        self.assertEqual(evaluate(payload(), parallel_agents=None)["status"], "conservative")

    def test_no_account_pin(self):
        self.assertFalse(evaluate(payload(), expected_account=None)["eligible_for_production_preflight"])

    def test_wrong_account(self):
        r = evaluate(payload(), expected_account="other")
        self.assertEqual(r["status"], "unknown")
        self.assertFalse(r["eligible_for_production_preflight"])

    def test_missing_window(self):
        p = payload()
        p["rateLimits"]["secondary"] = None
        self.assertEqual(evaluate(p)["status"], "unknown")
        p["rateLimits"]["primary"]["usedPercent"] = 99
        self.assertEqual(evaluate(p)["status"], "safe_stop")

    def test_wrong_window(self):
        p = payload()
        p["rateLimits"]["primary"]["windowDurationMins"] = 15
        self.assertEqual(evaluate(p)["status"], "unknown")

    def test_past_reset(self):
        p = payload()
        p["rateLimits"]["primary"]["resetsAt"] = 999
        self.assertEqual(evaluate(p)["status"], "unknown")

    def test_ordinary_denial(self):
        p = payload()
        p["ordinaryUsageAllowed"] = False
        self.assertEqual(evaluate(p)["status"], "safe_stop")

    def test_ordinary_missing(self):
        p = payload()
        del p["ordinaryUsageAllowed"]
        self.assertEqual(evaluate(p)["status"], "conservative")
        self.assertFalse(evaluate(p)["eligible_for_production_preflight"])

    def test_reached(self):
        p = payload()
        p["rateLimits"]["rateLimitReachedType"] = "workspaceMemberUsageLimitReached"
        self.assertEqual(evaluate(p)["status"], "safe_stop")

    def test_individual(self):
        p = payload()
        p["rateLimits"]["individualLimit"] = {"limit": "100", "remainingPercent": 8}
        self.assertEqual(evaluate(p)["status"], "safe_stop")

    def test_multi_bucket(self):
        p = payload()
        p["rateLimitsByLimitId"] = {"codex": p["rateLimits"], "other": {
            "limitId": "other", "primary": {"usedPercent": 98, "windowDurationMins": 60}}}
        self.assertFalse(evaluate(p)["eligible_for_production_preflight"])
        self.assertEqual(evaluate(p, extra_buckets=["other"])["status"], "safe_stop")
        self.assertEqual(evaluate(p, extra_buckets=["missing"])["status"], "unknown")

    def test_legacy_wrong_id(self):
        p = payload()
        p["rateLimits"]["limitId"] = "other"
        self.assertEqual(evaluate(p)["status"], "unknown")

    def test_bad_types(self):
        p = payload()
        p["rateLimits"]["primary"]["usedPercent"] = True
        self.assertEqual(evaluate(p)["status"], "unknown")

    def test_fixture(self):
        self.assertFalse(evaluate(payload(), live=False)["eligible_for_production_preflight"])

    def test_empty(self):
        self.assertEqual(evaluate({})["status"], "unknown")


@unittest.skipUnless(os.name == "posix", "mock executable uses POSIX shebang")
class ProtocolTests(unittest.TestCase):
    def fake(self, body, timeout=2):
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "fake-codex"
            binary.write_text("#!" + sys.executable + "\n" +
                "import json,sys,time\nassert sys.argv[1:]==['app-server','--listen','stdio://']\n" + body)
            binary.chmod(0o700)
            return q.read_rpc(str(binary), timeout)

    def test_read_and_notification(self):
        r = self.fake("""
m=json.loads(input()); assert m['method']=='initialize'
print(json.dumps({'id':m['id'],'result':{}}),flush=True)
m=json.loads(input()); assert m['method']=='initialized'
m=json.loads(input()); assert m['method']=='account/rateLimits/read'
print(json.dumps({'method':'account/rateLimits/updated','params':{}}),flush=True)
print(json.dumps({'id':m['id'],'result':{'ordinaryUsageAllowed':True}}),flush=True)
assert not sys.stdin.read()
""")
        self.assertTrue(r["ordinaryUsageAllowed"])

    def test_rpc_error(self):
        with self.assertRaises(q.ProbeError):
            self.fake("m=json.loads(input()); print(json.dumps({'id':m['id'],'error':{'code':-1}}),flush=True)")

    def test_timeout(self):
        with self.assertRaisesRegex(q.ProbeError, "rpc_timeout"):
            self.fake("time.sleep(10)", timeout=0.15)

    def test_invalid_json(self):
        with self.assertRaises(q.ProbeError):
            self.fake("print('not json',flush=True)")


class CheckpointTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.data = {key: "test value" for key in c.FIELDS}
        self.data["state"] = "planned"

    def tearDown(self):
        self.temp.cleanup()

    def test_append_resume(self):
        self.assertIsNone(c.latest(self.root, "task"))
        self.assertEqual(c.append(self.root, "task", 0, self.data)["revision"], 1)
        self.data["state"] = "verified"
        c.append(self.root, "task", 1, self.data)
        self.assertEqual(c.latest(self.root, "task")["state"], "verified")
        self.assertEqual(len(list((self.root / "task").glob("*.json"))), 2)
        self.assertEqual(c.list_tasks(self.root)[0]["revision"], 2)

    def test_stale(self):
        c.append(self.root, "task", 0, self.data)
        with self.assertRaises(ValueError):
            c.append(self.root, "task", 0, self.data)

    def test_concurrent(self):
        def write(_):
            try:
                c.append(self.root, "task", 0, self.data)
                return True
            except ValueError:
                return False
        with concurrent.futures.ThreadPoolExecutor(8) as executor:
            results = list(executor.map(write, range(8)))
        self.assertEqual(sum(results), 1)

    def test_distinct_tasks(self):
        c.append(self.root, "task-a", 0, self.data)
        c.append(self.root, "task-b", 0, self.data)
        self.assertEqual(len(c.list_tasks(self.root)), 2)

    def test_path_traversal(self):
        with self.assertRaises(ValueError):
            c.append(self.root, "../oops", 0, self.data)

    def test_missing_fields(self):
        del self.data["rollback"]
        with self.assertRaises(ValueError):
            c.append(self.root, "task", 0, self.data)


if __name__ == "__main__":
    unittest.main()
