import unittest

from bot import extract_supported_urls, is_supported_url


class UrlExtractionTests(unittest.TestCase):
    def test_supported_hosts(self):
        self.assertTrue(is_supported_url("https://www.youtube.com/watch?v=abc"))
        self.assertTrue(is_supported_url("https://youtu.be/abc"))
        self.assertTrue(is_supported_url("https://www.instagram.com/reel/abc/"))
        self.assertTrue(is_supported_url("https://x.com/user/status/123"))
        self.assertTrue(is_supported_url("https://twitter.com/user/status/123"))

    def test_unsupported_hosts(self):
        self.assertFalse(is_supported_url("https://example.com/video"))
        self.assertFalse(is_supported_url("https://youtube.com.evil.example/watch?v=abc"))

    def test_extract_from_group_message(self):
        text = "اینو ببین https://youtu.be/abc123 و اینم https://example.com/nope."
        self.assertEqual(extract_supported_urls(text), ["https://youtu.be/abc123"])


if __name__ == "__main__":
    unittest.main()
