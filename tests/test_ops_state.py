"""tools/review/ops_state.py 자체 테스트 (임시 폴더만 씀, 실제 data/ 는 건드리지 않음)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "review"))
import ops_state as ops  # noqa: E402


def tmp_file():
    return Path(tempfile.mkdtemp()) / "ops_state.json"


class LoadSave(unittest.TestCase):
    def test_missing_file_is_empty_state(self):
        st = ops.load(tmp_file())
        self.assertEqual(st, {"lock": None, "pending": [], "log": []})

    def test_roundtrip_korean(self):
        p = tmp_file()
        st = ops.load(p)
        ops.add_pending(st, "P-1", "ebsi:h3", "해설 그림 11장 반영", files=["a.jsonl"], user_steps=["06 --refresh"])
        ops.save(p, st)
        self.assertEqual(ops.load(p), st)
        self.assertIn("해설 그림", p.read_text(encoding="utf-8"))

    def test_failed_save_keeps_old_file(self):
        p = tmp_file()
        ops.save(p, {"lock": None, "pending": [], "log": [{"event": "처음"}]})
        before = p.read_text(encoding="utf-8")
        with mock.patch.object(ops.json, "dump", side_effect=RuntimeError("디스크 꽉 참")):
            with self.assertRaises(RuntimeError):
                ops.save(p, {"lock": None, "pending": [], "log": [{"event": "나중"}]})
        self.assertEqual(p.read_text(encoding="utf-8"), before)
        self.assertEqual([x.name for x in p.parent.iterdir()], [p.name])   # 임시 파일도 안 남음


class CanStart(unittest.TestCase):
    def setUp(self):
        self.st = ops.load(tmp_file())

    def test_free(self):
        self.assertEqual(ops.can_start(self.st, "ebsi-add", "ebsi:h1"), (True, []))

    def test_lock_blocks_everything(self):                      # R1
        ops.acquire(self.st, "report-triage", "aihub", step="2 검증")
        ok, why = ops.can_start(self.st, "ebsi-add", "ebsi:h1")
        self.assertFalse(ok)
        self.assertTrue(any("report-triage" in w for w in why))

    def test_pending_same_area_blocks(self):                    # R2
        ops.add_pending(self.st, "P-1", "ebsi:h1", "stale 4행")
        ok, why = ops.can_start(self.st, "ebsi-add", "ebsi:h1")
        self.assertFalse(ok)
        self.assertTrue(any("P-1" in w for w in why))

    def test_pending_other_area_allows(self):
        ops.add_pending(self.st, "P-1", "ebsi:h3", "해설 그림")
        self.assertEqual(ops.can_start(self.st, "ebsi-add", "ebsi:h1"), (True, []))

    def test_done_pending_allows(self):
        ops.add_pending(self.st, "P-1", "ebsi:h1", "stale 4행")
        ops.mark_done(self.st, "P-1")
        self.assertEqual(ops.can_start(self.st, "ebsi-add", "ebsi:h1"), (True, []))

    def test_decision_item_does_not_block(self):
        ops.add_pending(self.st, "D-1", "ebsi:h1", "머리글 그림 고칠지", kind="결정")
        self.assertEqual(ops.can_start(self.st, "ebsi-add", "ebsi:h1"), (True, []))

    def test_bad_area(self):
        with self.assertRaises(ValueError):
            ops.can_start(self.st, "ebsi-add", "ebsi:h4")


class Lock(unittest.TestCase):
    def test_acquire_release(self):
        st = ops.load(tmp_file())
        ops.acquire(st, "ebsi-add", "ebsi:h1", step="0 사전 점검")
        ops.set_step(st, "5 원본 대조", waiting="G3")
        self.assertEqual(st["lock"]["waiting"], "G3")
        with self.assertRaises(ops.OpsError):
            ops.acquire(st, "report-triage", "aihub")
        self.assertEqual(ops.release(st), "ebsi-add 잠금을 풀었어요")
        self.assertEqual(ops.release(st), "잠금 없음")
        self.assertEqual(ops.can_start(st, "report-triage", "aihub"), (True, []))

    def test_log_records_events(self):
        st = ops.load(tmp_file())
        ops.acquire(st, "ebsi-add", "ebsi:h1")
        ops.release(st)
        self.assertEqual(len(st["log"]), 2)


class Pending(unittest.TestCase):
    def test_duplicate_id_blocked(self):
        st = ops.load(tmp_file())
        ops.add_pending(st, "P-1", "ebsi:h1", "a")
        with self.assertRaises(ops.OpsError):
            ops.add_pending(st, "P-1", "ebsi:h1", "b")

    def test_mark_done_unknown_id(self):
        st = ops.load(tmp_file())
        with self.assertRaises(ops.OpsError):
            ops.mark_done(st, "P-없음")

    def test_mark_done(self):
        st = ops.load(tmp_file())
        ops.add_pending(st, "P-1", "ebsi:h1", "a")
        ops.mark_done(st, "P-1", note="06 실행함")
        item = st["pending"][0]
        self.assertEqual(item["status"], "완료")
        self.assertEqual(item["note"], "06 실행함")


class Order(unittest.TestCase):                                  # R3
    def test_triage_before_add_in_same_area(self):
        tasks = [("ebsi-add", "ebsi:h1"), ("report-triage", "ebsi:h1")]
        self.assertEqual(ops.order(tasks), [("report-triage", "ebsi:h1"), ("ebsi-add", "ebsi:h1")])

    def test_other_areas_keep_order(self):
        tasks = [("ebsi-add", "ebsi:h1"), ("report-triage", "aihub")]
        self.assertEqual(ops.order(tasks), tasks)


class Cli(unittest.TestCase):
    def test_status_and_pending_commands(self):
        p = tmp_file()
        self.assertEqual(ops.main(["--file", str(p), "pending", "add", "P-1", "ebsi:h3", "해설 그림",
                                   "--step", "Storage 15장", "--step", "06 --refresh"]), 0)
        self.assertEqual(ops.main(["--file", str(p), "check", "ebsi-add", "ebsi:h3"]), 1)
        self.assertEqual(ops.main(["--file", str(p), "pending", "done", "P-1"]), 0)
        self.assertEqual(ops.main(["--file", str(p), "check", "ebsi-add", "ebsi:h3"]), 0)
        self.assertEqual(ops.main(["--file", str(p), "status"]), 0)
        data = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(data["pending"][0]["user_steps"], ["Storage 15장", "06 --refresh"])


if __name__ == "__main__":
    unittest.main()
