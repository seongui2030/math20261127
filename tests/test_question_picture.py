"""보기가 그림인 문항: 문제 풀기 화면이 번호 없는 그림 조각 대신 원본 문항 이미지(번호 있음)를 보여 주는지.
(tools/choice_figure_fix_plan.md, 2023_03_hs1_q05·2020_03_hs1_q14 모양)"""
import unittest
from unittest import mock

from app import images
from app import main as m
from app.engine import Pool, Rules
from app.tutor import Tutor

BLANK = ["① ", "② ", "③ ", "④ ", "⑤ "]
ITEM = "ebsi/h1/2023_03_hs1/q05.png"
FIGS = ["ebsi/h1/2023_03_hs1/q05_fig1.png", "ebsi/h1/2023_03_hs1/q05_fig2.png"]


def view(**kw):
    v = {"figure_paths": list(FIGS), "item_image_path": ITEM, "show_item_image": True}
    v.update(kw)
    return v


class ChoicesArePictures(unittest.TestCase):
    def test_all_blank_labels(self):
        self.assertTrue(images.choices_are_pictures(BLANK))

    def test_label_without_space_empty_and_none(self):                    # 8
        self.assertTrue(images.choices_are_pictures(["①", "", None, "④  ", "⑤"]))

    def test_text_choices(self):
        self.assertFalse(images.choices_are_pictures(["① 3", "② 4", "③ 5", "④ 6", "⑤ 7"]))

    def test_partly_blank(self):
        self.assertFalse(images.choices_are_pictures(["① ", "② 4", "③ ", "④ ", "⑤ "]))

    def test_no_choices(self):                                            # 주관식
        self.assertFalse(images.choices_are_pictures([]))
        self.assertFalse(images.choices_are_pictures(None))


class QuestionPicturePaths(unittest.TestCase):
    def test_q05_shape_uses_item_image(self):                             # 1
        self.assertEqual(images.question_picture_paths(view(), BLANK), ([ITEM], "원본 문항"))

    def test_q14_shape_with_problem_figure_uses_item_image(self):         # 2
        v = view(figure_paths=["a/q14_fig1.png", "a/q14_fig2.png", "a/q14_fig3.png"], item_image_path="a/q14.png")
        self.assertEqual(images.question_picture_paths(v, BLANK), (["a/q14.png"], "원본 문항"))

    def test_blank_but_no_item_image_keeps_figures(self):                # 3
        self.assertEqual(images.question_picture_paths(view(show_item_image=False), BLANK), (FIGS, "그림"))
        self.assertEqual(images.question_picture_paths(view(item_image_path=None), BLANK), (FIGS, "그림"))

    def test_text_choices_keep_figures(self):                             # 4 (지금 동작)
        self.assertEqual(images.question_picture_paths(view(), ["① 3", "② 4"]), (FIGS, "그림"))

    def test_partly_blank_keeps_figures(self):                            # 5 (지금 동작)
        self.assertEqual(images.question_picture_paths(view(), ["① ", "② 4"]), (FIGS, "그림"))

    def test_no_figures_uses_item_image(self):                            # 6 (지금 동작)
        self.assertEqual(images.question_picture_paths(view(figure_paths=[]), ["① 3"]), ([ITEM], "원본 문항"))

    def test_short_answer_keeps_figures(self):                            # 7
        self.assertEqual(images.question_picture_paths(view(), []), (FIGS, "그림"))

    def test_nothing(self):
        self.assertEqual(images.question_picture_paths({"figure_paths": None}, ["① 3"]), ([], ""))


UNITS = [{"id": "M33", "name": "상관관계", "level": "middle", "areas": ["stats"]}]


def question(**kw):
    q = {"id": "Q1", "source": "ebsi", "source_ref": "2023_03_hs1_q05", "unit_id": "M33", "difficulty": "mid",
         "qtype": "multiple_choice", "stem_md": "산점도로 가장 적절한 것은?", "choices": list(BLANK),
         "answer": "2", "solution_md": "해설", "figure_paths": list(FIGS), "item_image_path": ITEM,
         "show_item_image": True}
    q.update(kw)
    return q


class RenderQuestion(unittest.TestCase):                                  # 9: 화면 연결
    def setUp(self):
        self.old = dict(m.TUTORS)

    def tearDown(self):
        m.TUTORS.clear()
        m.TUTORS.update(self.old)

    def render(self, q, loader):
        tutor = Tutor(Pool([q]), UNITS, rules=Rules(min_pool=1))
        m.TUTORS["teacher"] = m.TUTORS["student"] = tutor
        c = {"uid": "s1", "role": "student", "name": "테스트", "unit": "M33", "st": tutor.start("M33", "중", seed=1)}
        calls = []

        def fake_load(paths):
            calls.append(list(paths or []))
            return loader(paths)
        with mock.patch.object(m, "load_stack", side_effect=fake_load):
            out = m.render_question(c)
        return out[m.q_img], calls

    def test_q05_shows_item_image(self):
        img, calls = self.render(question(), lambda p: "IMAGE")
        self.assertEqual(calls, [[ITEM]])
        self.assertEqual((img["value"], img["label"], img["visible"]), ("IMAGE", "원본 문항", True))

    def test_text_choices_still_show_figures(self):
        q = question(choices=["① 양", "② 음", "③ 없음", "④ 가로", "⑤ 원"])
        img, calls = self.render(q, lambda p: "IMAGE")
        self.assertEqual(calls, [FIGS])
        self.assertEqual(img["label"], "그림")

    def test_figures_fail_then_item_image(self):                          # 그림을 못 읽으면 원본 이미지로 한 번 더 (지금 동작)
        q = question(choices=["① 양", "② 음", "③ 없음", "④ 가로", "⑤ 원"])
        img, calls = self.render(q, lambda p: None if p == FIGS else "IMAGE")
        self.assertEqual(calls, [FIGS, [ITEM]])
        self.assertEqual(img["label"], "원본 문항")


if __name__ == "__main__":
    unittest.main()
