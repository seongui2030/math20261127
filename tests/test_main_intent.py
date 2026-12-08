"""'자연어로 시작하기' 입력상자: 학생이 입력할 수 있고(버튼·Enter 연결), 입력하면 기존 카드 흐름으로 이어지는지."""
import unittest

from app import main as m
from app.engine import Pool
from app.tutor import Tutor

UNITS = [{"id": "M35", "name": "확률", "level": "middle", "areas": ["middle"]},
         {"id": "U20", "name": "순열과 조합", "level": "high", "areas": ["common", "stats"]}]


def _rows(unit_id, counts):
    out = []
    for lv, n in counts.items():
        for i in range(n):
            out.append({"source": "t", "source_ref": f"{unit_id}-{lv}-{i}", "unit_id": unit_id, "difficulty": lv,
                        "qtype": "multiple_choice", "stem_md": f"{unit_id} {lv} 문제 {i}",
                        "choices": ["① 1", "② 2", "③ 3", "④ 4", "⑤ 5"], "answer": "1",
                        "solution_md": "해설", "status": "published", "rights_status": "cleared"})
    return out


class TestIntentInputWiring(unittest.TestCase):
    """화면 설정: 입력상자가 입력 가능하고, '찾아서 시작' 버튼과 Enter 가 검색에 연결돼 있어야 한다."""

    @classmethod
    def setUpClass(cls):
        cfg = m.demo.get_config_file() if hasattr(m.demo, "get_config_file") else m.demo.config
        cls.comp = next(x for x in cfg["components"] if x["id"] == m.intent_query._id)
        cls.deps = cfg["dependencies"]

    def _deps_for(self, comp_id, event):
        return [d for d in self.deps if [comp_id, event] in [list(t) for t in d.get("targets", [])]]

    def test_textbox_is_interactive(self):
        self.assertTrue(self.comp["props"].get("interactive"), "입력상자가 읽기 전용이면 학생이 글자를 칠 수 없음")

    def test_button_inside_box_runs_search_with_query(self):
        # '찾아서 시작'은 입력칸 안쪽 버튼(submit_btn) -> 누르면 Enter 와 같은 submit 이벤트
        self.assertEqual(self.comp["props"].get("submit_btn"), "찾아서 시작")
        deps = self._deps_for(m.intent_query._id, "submit")
        self.assertEqual(len(deps), 1, "'찾아서 시작' 버튼(입력칸 안)에 연결된 동작이 없음")
        self.assertIn(m.intent_query._id, deps[0]["inputs"])
        self.assertIn(m.ctx._id, deps[0]["inputs"])

    def test_enter_key_runs_search_with_query(self):
        deps = self._deps_for(m.intent_query._id, "submit")
        self.assertEqual(len(deps), 1, "입력상자에서 Enter 를 눌러도 검색되지 않음")
        self.assertIn(m.intent_query._id, deps[0]["inputs"])


class TestIntentWording(unittest.TestCase):
    """문구: 고등학생에게 친근한 입력상자 이름 + 예시는 입력상자 안 흐린 글씨(placeholder)로, 제목 아래 예시 줄은 없음."""

    @classmethod
    def setUpClass(cls):
        cfg = m.demo.get_config_file() if hasattr(m.demo, "get_config_file") else m.demo.config
        cls.comps = cfg["components"]
        cls.box = next(x for x in cls.comps if x["id"] == m.intent_query._id)["props"]
        cls.texts = [str(x["props"].get("value") or "") for x in cls.comps if x.get("type") == "markdown"]

    def test_label(self):
        self.assertEqual(self.box["label"], "🔎 바로 찾기: 풀고 싶은 단원이나 문제, 그냥 말해 줘")

    def test_placeholder_has_examples(self):
        self.assertEqual(self.box["placeholder"], "예: 주사위 문제, 확률 문제, 중학교 확률 하 단계부터")

    def test_old_example_line_and_duplicate_title_removed(self):
        joined = "\n".join(self.texts)
        self.assertNotIn("자연어로 시작하기", joined)             # 제목은 없애고 입력칸 이름 하나만 (첫 화면 정리 3번)
        for old in ("보름달과 관련된 문제", "확률 문제를 풀고 싶어", "무엇을 공부하고 싶나요?"):
            self.assertNotIn(old, joined, old)
        self.assertNotEqual(self.box["label"], "무엇을 공부하고 싶나요?")


class TestNaturalStart(unittest.TestCase):
    """검색 동작: 학생 공개 문항 풀만 쓰고, 기존 난이도·풀이 화면으로 이어진다."""

    def setUp(self):
        self.old_tutors, self.old_units = dict(m.TUTORS), list(m._UNITS)
        rows = _rows("M35", {"low": 12, "mid": 12, "high": 12}) + _rows("U20", {"low": 12, "mid": 12, "high": 12})
        rows.append({"source": "t", "source_ref": "M35-moon", "unit_id": "M35", "difficulty": "mid",
                     "qtype": "multiple_choice", "stem_md": "보름달이 뜨는 밤에 주사위를 던질 때의 확률은?",
                     "choices": ["① 1", "② 2", "③ 3", "④ 4", "⑤ 5"], "answer": "3",
                     "solution_md": "비밀해설", "status": "published", "rights_status": "cleared"})
        tutor = Tutor(Pool(rows), UNITS)
        m.TUTORS["student"] = tutor
        m.TUTORS["teacher"] = tutor
        m._UNITS[:] = UNITS
        self.c = {"uid": "s1", "role": "student", "name": "김학생"}

    def tearDown(self):
        m.TUTORS.clear()
        m.TUTORS.update(self.old_tutors)
        m._UNITS[:] = self.old_units

    def test_unit_name_goes_to_level_cards(self):
        out = m.natural_start("확률 문제를 풀고 싶어", self.c)
        self.assertTrue(out[m.level_col]["visible"], "난이도 카드 화면으로 가야 함")
        self.assertIn("확률", out[m.intent_md])
        self.assertEqual(out[m.ctx]["unit"], "M35")

    def test_unit_and_level_starts_first_question(self):
        out = m.natural_start("중학교 확률 하 단계부터", self.c)
        self.assertTrue(out[m.quiz_col]["visible"], "바로 첫 문제가 나와야 함")
        self.assertIn("난이도 하", out[m.q_md])

    def test_situation_opens_matching_question_without_answer(self):
        out = m.natural_start("보름달과 관련된 문제", self.c)
        self.assertTrue(out[m.quiz_col]["visible"])
        self.assertIn("보름달", out[m.q_md])
        self.assertNotIn("비밀해설", out[m.q_md], "해설은 제출 전에 보이면 안 됨")

    def test_empty_query_asks_for_input(self):
        out = m.natural_start("   ", self.c)
        self.assertIn("입력해 주세요", out[m.intent_md])
        self.assertNotIn(m.quiz_col, out)

    def test_no_match_keeps_area_cards(self):
        out = m.natural_start("zzzz", self.c)
        self.assertIn("찾지 못했어요", out[m.intent_md])
        self.assertNotIn(m.quiz_col, out)


if __name__ == "__main__":
    unittest.main()
