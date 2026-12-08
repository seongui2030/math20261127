"""문제 풀기 첫 화면 정리: 위쪽 사용자 줄(이름 줄 + 메뉴 줄, 링크가 쪼개지지 않게), 대시보드와 같은 메뉴,
'바로 찾기' 입력칸 옆의 작은 보조 버튼, 영역 카드는 그대로."""
import unittest

from app import main as m


def _config():
    return m.demo.get_config_file() if hasattr(m.demo, "get_config_file") else m.demo.config


def _find(node, comp_id):
    if node.get("id") == comp_id:
        return node
    for ch in node.get("children", []) or []:
        hit = _find(ch, comp_id)
        if hit:
            return hit
    return None


def _parent(node, comp_id):
    for ch in node.get("children", []) or []:
        if ch.get("id") == comp_id:
            return node
        hit = _parent(ch, comp_id)
        if hit:
            return hit
    return None


def user(role, label="1학년 10반 99번"):
    return {"uid": "u1", "email": "u@x", "name": "테스트멘토", "role": role, "label": label}


class TestWhoLine(unittest.TestCase):
    def test_name_line_and_menu_line_are_separate(self):
        who = m.who_line(user("student"))
        first, second = who.split("\n", 1)
        self.assertIn("1학년 10반 99번 테스트멘토", first)
        self.assertIn("(학생)", first)
        self.assertNotIn("로그아웃", first)                       # 로그아웃은 메뉴 줄로
        self.assertIn("[로그아웃](/logout)", second)

    def test_student_menu_is_three_items(self):
        menu = m.who_line(user("student")).split("\n", 1)[1]
        self.assertEqual(menu, "[✏️ 문제 풀기](/app) · [📅 내 기록](/me) · [로그아웃](/logout)")

    def test_teacher_and_admin_menu(self):
        t = m.who_line(user("teacher", "")).split("\n", 1)[1]
        self.assertEqual(t, "[✏️ 문제 풀기](/app) · [📅 내 기록](/me) · [👩‍🏫 교사](/teacher) · [로그아웃](/logout)")
        a = m.who_line(user("admin", "")).split("\n", 1)[1]
        self.assertEqual(a, "[✏️ 문제 풀기](/app) · [📅 내 기록](/me) · [🛠️ 관리자](/admin) · [로그아웃](/logout)")

    def test_no_label(self):
        self.assertTrue(m.who_line(user("teacher", "")).startswith("👤 **테스트멘토** (교사)"))

    def test_links_do_not_break_inside(self):
        cfg = _config()
        comp = next(x for x in cfg["components"] if x["id"] == m.who_md._id)
        self.assertIn("topbar", comp["props"].get("elem_classes") or [])
        self.assertRegex(m.CSS, r"\.topbar a\s*\{[^}]*white-space:\s*nowrap")


class TestSearchRow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cfg = _config()
        cls.cfg = cfg
        cls.comps = {x["id"]: x for x in cfg["components"]}
        cls.area = _find(cfg["layout"], m.area_col._id)

    def test_label_single_title(self):
        props = self.comps[m.intent_query._id]["props"]
        self.assertEqual(props["label"], "🔎 바로 찾기: 풀고 싶은 단원이나 문제, 그냥 말해 줘")
        md = [str(x["props"].get("value") or "") for x in self.cfg["components"] if x.get("type") == "markdown"]
        self.assertFalse(any("자연어로 시작하기" in t for t in md), "제목과 입력칸 이름이 같은 말을 두 번 하지 않게")

    def test_search_button_inside_box(self):
        props = self.comps[m.intent_query._id]["props"]
        self.assertEqual(props.get("submit_btn"), "찾아서 시작")             # 입력칸 안쪽 오른쪽 버튼
        self.assertFalse(hasattr(m, "intent_btn"), "바깥 버튼은 없앰")
        self.assertFalse(any(x.get("type") == "button" and x["props"].get("value") == "찾아서 시작"
                             for x in self.cfg["components"]))

    def test_area_cards_unchanged(self):
        for b in m.area_btns.values():
            props = self.comps[b._id]["props"]
            self.assertIn("card", props.get("elem_classes") or [])
            self.assertEqual(props.get("variant"), "secondary")                     # 카드 색 그대로
        kids = [ch["id"] for ch in self.area["children"]]
        i_search = next(i for i, ch in enumerate(self.area["children"]) if _find(ch, m.intent_query._id))
        i_cards = next(i for i, ch in enumerate(self.area["children"]) if _find(ch, next(iter(m.area_btns.values()))._id))
        self.assertLess(i_search, i_cards, "배치 순서(바로 찾기 -> 영역 카드)는 그대로")
        self.assertIn(m.intent_md._id, kids)


if __name__ == "__main__":
    unittest.main()
