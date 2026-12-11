"""오늘의 급식(중식) 카드 — 나이스 급식 API 응답 정리·하루 캐시·실패 처리 (인터넷 없이 시험)."""
import unittest
from datetime import date
from unittest import mock

from app import meal as M

DAY = date(2026, 12, 11)          # 금요일

ROW = {"ATPT_OFCDC_SC_CODE": "X00", "SD_SCHUL_CODE": "0000000", "MMEAL_SC_CODE": "2", "MMEAL_SC_NM": "중식",
       "MLSV_YMD": "20261211",
       "DDISH_NM": "쌀밥(자율:잡곡밥)m <br/>떡국m (1.5.6.13.16)<br/>감자채볶음m (5)<br/>방울핫도그m (1.2.5.6.10.12.13)"
                   "<br/>배추김치(완) (9.13)<br/>열대과일샐러드m ()<br/>참나물무침s",
       "CAL_INFO": "813.4 Kcal"}
OK = {"mealServiceDietInfo": [{"head": [{"list_total_count": 1},
                                        {"RESULT": {"CODE": "INFO-000", "MESSAGE": "정상 처리되었습니다."}}]},
                              {"row": [ROW]}]}
NO_DATA = {"RESULT": {"CODE": "INFO-200", "MESSAGE": "해당하는 데이터가 없습니다."}}
BAD_KEY = {"RESULT": {"CODE": "ERROR-290", "MESSAGE": "인증키가 유효하지 않습니다."}}


class TestParse(unittest.TestCase):
    def test_dish_markers_and_allergy_numbers(self):
        self.assertEqual(M.parse_dish("떡국m (1.5.6.13.16)"), {"name": "떡국", "allergens": [1, 5, 6, 13, 16]})
        self.assertEqual(M.parse_dish("쌀밥(자율:잡곡밥)m "), {"name": "쌀밥(자율:잡곡밥)", "allergens": []})
        self.assertEqual(M.parse_dish("배추김치(완) (9.13)"), {"name": "배추김치(완)", "allergens": [9, 13]})
        self.assertEqual(M.parse_dish("열대과일샐러드m ()"), {"name": "열대과일샐러드", "allergens": []})
        self.assertEqual(M.parse_dish("참나물무침s"), {"name": "참나물무침", "allergens": []})
        self.assertEqual(M.parse_dish("돈까스*5.6.10."), {"name": "돈까스", "allergens": [5, 6, 10]})   # 옛 형식(괄호 없음)
        self.assertEqual(M.parse_dish("명태까스&amp;소스"), {"name": "명태까스&소스", "allergens": []})
        self.assertEqual(M.parse_dish("우유 (2.99)")["allergens"], [2])        # 1~19 밖 번호는 버림

    def test_parse_meal(self):
        m = M.parse_meal(OK)
        self.assertEqual([d["name"] for d in m["dishes"]],
                         ["쌀밥(자율:잡곡밥)", "떡국", "감자채볶음", "방울핫도그", "배추김치(완)", "열대과일샐러드", "참나물무침"])
        self.assertEqual(m["kcal"], "813.4 Kcal")

    def test_no_meal_day_is_none(self):
        self.assertIsNone(M.parse_meal(NO_DATA))

    def test_api_error_raises(self):
        with self.assertRaises(ValueError):
            M.parse_meal(BAD_KEY)
        with self.assertRaises(ValueError):
            M.parse_meal({"이상한": "응답"})

    def test_allergen_names(self):
        self.assertEqual(M.allergen_names([1, 5, 6, 13, 16]), "난류·대두·밀·아황산류·쇠고기")
        self.assertEqual(M.ALLERGENS[18], "조개류(굴·전복·홍합 포함)")


class TestConfig(unittest.TestCase):
    def test_school_setting(self):
        self.assertEqual(M.school_of("X00:0000000"), ("X00", "0000000"))
        self.assertEqual(M.school_of(" x00 : 0000000 "), ("X00", "0000000"))
        for bad in ("", None, "X00", "X00:abc", "X00:0000000:1", "../x:1"):
            self.assertIsNone(M.school_of(bad), bad)

    def test_url(self):
        u = M.api_url(("X00", "0000000"), DAY, "")
        self.assertIn("open.neis.go.kr/hub/mealServiceDietInfo?", u)
        for part in ("Type=json", "ATPT_OFCDC_SC_CODE=X00", "SD_SCHUL_CODE=0000000", "MLSV_YMD=20261211", "MMEAL_SC_CODE=2"):
            self.assertIn(part, u)
        self.assertNotIn("KEY=", u)
        self.assertIn("KEY=abc", M.api_url(("X00", "0000000"), DAY, "abc"))


class TestCache(unittest.TestCase):
    def setUp(self):
        self.cache = M.MealCache()
        self.calls = 0
        self.t = 1000.0

    def fetch_ok(self, url):
        self.calls += 1
        return OK

    def fetch_fail(self, url):
        self.calls += 1
        raise OSError("timeout")

    def get(self, fetch, day=DAY):
        return self.cache.get(("X00", "0000000"), day, "", fetch, now=self.t)

    def test_one_call_per_day(self):
        for _ in range(5):
            self.assertEqual(self.get(self.fetch_ok)["kcal"], "813.4 Kcal")
        self.assertEqual(self.calls, 1)
        self.get(self.fetch_ok, date(2026, 12, 14))            # 날이 바뀌면 다시 받음
        self.assertEqual(self.calls, 2)

    def test_no_meal_day_cached(self):
        for _ in range(3):
            self.assertIsNone(self.get(lambda u: (setattr(self, "calls", self.calls + 1), NO_DATA)[1]))
        self.assertEqual(self.calls, 1)

    def test_failure_retried_after_wait(self):
        self.assertIsNone(self.get(self.fetch_fail))
        self.assertIsNone(self.get(self.fetch_fail))            # 바로 다시 부르지 않음
        self.assertEqual(self.calls, 1)
        self.t += M.RETRY_SECONDS + 1
        self.assertEqual(self.get(self.fetch_ok)["kcal"], "813.4 Kcal")
        self.assertEqual(self.calls, 2)


class TestCard(unittest.TestCase):
    def test_card_html(self):
        h = M.card_html(M.parse_meal(OK), DAY)
        self.assertIn("🍱 오늘 점심", h)
        self.assertIn("12월 11일 (금)", h)
        self.assertIn("쌀밥(자율:잡곡밥) · 떡국 · 감자채볶음", h)
        self.assertIn("813.4 Kcal", h)
        self.assertIn("<details", h)
        self.assertIn("떡국 — 난류·대두·밀·아황산류·쇠고기", h)
        self.assertNotIn("쌀밥(자율:잡곡밥) —", h)              # 알레르기 없는 메뉴는 목록에 안 나옴
        self.assertNotIn("<br", h)

    def test_card_escapes_html(self):
        h = M.card_html({"dishes": [{"name": "<script>x</script>", "allergens": [1]}], "kcal": "<b>1</b>"}, DAY)
        self.assertNotIn("<script>", h)
        self.assertNotIn("<b>1</b>", h)

    def test_no_allergy_no_details(self):
        h = M.card_html({"dishes": [{"name": "쌀밥", "allergens": []}], "kcal": ""}, DAY)
        self.assertNotIn("<details", h)
        self.assertNotIn("열량", h)

    def test_today_card_off_without_setting(self):
        fetch = mock.Mock(side_effect=AssertionError("인터넷에 접속하면 안 됨"))
        with mock.patch.dict("os.environ", {"MEAL_SCHOOL": "", "NEIS_SCHOOL": ""}):
            self.assertEqual(M.today_card(DAY, fetch=fetch, cache=M.MealCache()), "")

    def test_today_card_on(self):
        with mock.patch.dict("os.environ", {"MEAL_SCHOOL": "X00:0000000", "NEIS_KEY": "k"}):
            seen = []
            h = M.today_card(DAY, fetch=lambda u: (seen.append(u), OK)[1], cache=M.MealCache())
        self.assertIn("떡국", h)
        self.assertIn("KEY=k", seen[0])

    def test_today_card_never_raises(self):
        with mock.patch.dict("os.environ", {"MEAL_SCHOOL": "X00:0000000"}):
            self.assertEqual(M.today_card(DAY, fetch=lambda u: BAD_KEY, cache=M.MealCache()), "")
            self.assertEqual(M.today_card(DAY, fetch=lambda u: 1 / 0, cache=M.MealCache()), "")


if __name__ == "__main__":
    unittest.main()
