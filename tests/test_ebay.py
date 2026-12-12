import io
import json
import unittest
import urllib.error
from unittest import mock

from dealhunter import ebay
from dealhunter.demo_data import ITEMS


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class EbayTests(unittest.TestCase):
    def test_token_then_search(self):
        calls = []

        def fake_urlopen(req, timeout=0):
            calls.append(req)
            if "oauth2/token" in req.full_url:
                return FakeResp(json.dumps({"access_token": "tok123", "expires_in": 7200}).encode())
            return FakeResp(json.dumps({"itemSummaries": ITEMS[:2]}).encode())

        with mock.patch("urllib.request.urlopen", fake_urlopen):
            c = ebay.EbayClient("app", "cert")
            items = c.search("Tesla P40 24GB", 400, "US")
            c.search("Tesla P40 24GB", 400, "US")      # token must be reused

        self.assertEqual(len(items), 2)
        token_calls = [r for r in calls if "oauth2/token" in r.full_url]
        self.assertEqual(len(token_calls), 1)
        self.assertTrue(token_calls[0].get_header("Authorization").startswith("Basic "))
        search = calls[1]
        self.assertEqual(search.get_header("Authorization"), "Bearer tok123")
        self.assertIn("price:[1..400]", search.full_url)
        self.assertIn("itemLocationCountry:US", search.full_url)
        self.assertIn("q=Tesla+P40+24GB", search.full_url)

    def test_bad_keys_message(self):
        def fake_urlopen(req, timeout=0):
            raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, io.BytesIO(b"{}"))

        with mock.patch("urllib.request.urlopen", fake_urlopen):
            with self.assertRaises(ebay.EbayError) as cm:
                ebay.EbayClient("a", "b").token()
        self.assertIn("keys", str(cm.exception))

    def test_demo_client(self):
        got = ebay.DemoClient().search("HP Z440 workstation", 700)
        self.assertTrue(any("Z440" in i["title"] for i in got))


if __name__ == "__main__":
    unittest.main()
