"""그림 불러오기: 실패는 기억하지 않고(다음에 다시 시도), 성공만 기억한다 (2026-12-08 산점도 그림 신고)."""
import io
import os
import unittest
from unittest import mock

from PIL import Image

from app import images


def png_bytes(w=4, h=3):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), "white").save(buf, format="PNG")
    return buf.getvalue()


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class ImagesTest(unittest.TestCase):
    def setUp(self):
        images._fetch.cache_clear()
        self.env = mock.patch.dict(os.environ, {"FIGURE_BASE_URL": "https://example.test/storage/figures/"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        images._fetch.cache_clear()

    def test_failure_is_not_cached(self):
        calls = []

        def urlopen(req, timeout=None):
            calls.append(req)
            if len(calls) == 1:
                raise OSError("일시적인 네트워크 오류")
            return FakeResp(png_bytes())
        with mock.patch.object(images.urllib.request, "urlopen", urlopen):
            self.assertIsNone(images.load_stack(["aihub/b/a.png"]))
            im = images.load_stack(["aihub/b/a.png"])
        self.assertIsNotNone(im)
        self.assertEqual(im.size, (4, 3))
        self.assertEqual(len(calls), 2)

    def test_success_is_cached_and_sends_user_agent(self):
        calls = []

        def urlopen(req, timeout=None):
            calls.append(req)
            return FakeResp(png_bytes())
        with mock.patch.object(images.urllib.request, "urlopen", urlopen):
            images.load_stack(["ebsi/h1/x.png"])
            images.load_stack(["ebsi/h1/x.png"])
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].full_url, "https://example.test/storage/figures/ebsi/h1/x.png")
        self.assertTrue(calls[0].get_header("User-agent"))

    def test_base_url_whitespace_is_stripped(self):
        """Space 변수에 붙여 넣을 때 섞인 공백·줄바꿈 때문에 Storage 가 400 을 돌려주던 문제 (12-08 로그)"""
        calls = []

        def urlopen(req, timeout=None):
            calls.append(req)
            return FakeResp(png_bytes())
        with mock.patch.dict(os.environ, {"FIGURE_BASE_URL": "  https://example.test/storage/figures/ \n"}), \
                mock.patch.object(images.urllib.request, "urlopen", urlopen):
            self.assertIsNotNone(images.load_stack(["aihub/b/m3_013134_1.png"]))
        self.assertEqual(calls[0].full_url, "https://example.test/storage/figures/aihub/b/m3_013134_1.png")

    def test_http_error_logs_reason_from_body(self):
        err = images.urllib.error.HTTPError("https://example.test/x", 400, "Bad Request", {},
                                            io.BytesIO(b'{"statusCode":"404","error":"not_found","message":"Object not found"}'))
        out = io.StringIO()
        with mock.patch.object(images.urllib.request, "urlopen", side_effect=err), mock.patch("sys.stdout", out):
            self.assertIsNone(images.load_stack(["aihub/b/none.png"]))
        log = out.getvalue()
        self.assertIn("400", log)
        self.assertIn("Object not found", log)
        self.assertIn("https://example.test/storage/figures/aihub/b/none.png", log)

    def test_bad_path_returns_none_without_request(self):
        with mock.patch.object(images.urllib.request, "urlopen", side_effect=AssertionError("요청하면 안 됨")):
            self.assertIsNone(images.load_stack(["../secret.png"]))
            self.assertIsNone(images.load_stack([""]))


if __name__ == "__main__":
    unittest.main()
