"""명단 CSV 검증 (app/roster.py): 08_import_roster.py 스크립트와 관리자 화면 업로드가 함께 쓴다."""
import importlib.util
import unittest
from pathlib import Path

from app import roster as RO

ROOT = Path(__file__).resolve().parents[1]
STU = "name,grade,class,number,email\n김하나,1,1,1,Hana@Gmail.com\n이둘,1,2,3,dul@gmail.com\n"
TEA = "name,grade,class,subject,email\n홍선생,1,1,수학,t@school.kr\nadmin,,,,boss@gmail.com\n"


class TestBuild(unittest.TestCase):
    def test_valid_rows(self):
        rows, problems = RO.build(RO.read_rows(STU), RO.read_rows(TEA), 2027)
        self.assertEqual(problems, [])
        by = {r["email"]: r for r in rows}
        self.assertEqual(by["hana@gmail.com"], {"email": "hana@gmail.com", "name": "김하나", "role": "student", "school_year": 2027,
                                                "grade": 1, "class_no": 1, "student_no": 1, "subject": None})
        self.assertEqual(by["t@school.kr"]["role"], "teacher")
        self.assertEqual(by["t@school.kr"]["subject"], "수학")
        self.assertEqual(by["boss@gmail.com"]["role"], "admin")

    def test_problems(self):
        stu = "name,grade,class,number,email\n가,1,1,1,a@naver.com\n나,일,1,2,b@gmail.com\n다,1,1,3,bad\n라,1,1,4,d@gmail.com\n마,1,1,5,d@gmail.com\n"
        rows, problems = RO.build(RO.read_rows(stu), [], 2027)
        text = " ".join(problems)
        self.assertIn("2행(가)", text)          # gmail 아님
        self.assertIn("3행(나)", text)          # 숫자 아님
        self.assertIn("4행(다)", text)          # 이메일 형식
        self.assertIn("이메일이 겹치는 사람: 마", text)   # 중복 (스크립트와 같은 규칙: 두 번째로 나온 사람)
        self.assertNotIn("@", text)             # 문제 목록에 이메일을 쓰지 않음

    def test_summary(self):
        rows, _ = RO.build(RO.read_rows(STU), RO.read_rows(TEA), 2027)
        s = RO.summary(rows)
        self.assertEqual(s["roles"], {"student": 2, "teacher": 1, "admin": 1})
        self.assertEqual(s["classes"], {(1, 1): 1, (1, 2): 1})


class TestDecode(unittest.TestCase):
    def test_utf8_bom_and_cp949(self):
        self.assertEqual(RO.decode_csv("﻿name\n김".encode("utf-8")), "name\n김")
        self.assertEqual(RO.decode_csv("name\n김하나".encode("cp949")), "name\n김하나")    # 엑셀 '저장'(ANSI)
        with self.assertRaises(ValueError):
            RO.decode_csv(b"\xff\xfe\x00\x00\x81")

    def test_header_spaces_and_case(self):
        rows = RO.read_rows(" Name , Grade,class ,number,EMAIL\n김,1,1,1,k@gmail.com\n")
        self.assertEqual(rows[0]["name"], "김")
        self.assertEqual(rows[0]["email"], "k@gmail.com")


class TestScriptUsesSharedRules(unittest.TestCase):
    def test_import_script_shares_build(self):
        spec = importlib.util.spec_from_file_location("import_roster", ROOT / "scripts" / "08_import_roster.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertIs(mod.build, RO.build)


if __name__ == "__main__":
    unittest.main()
