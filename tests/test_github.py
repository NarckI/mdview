import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from github_checks import FakeAPI
from test_mdview import M


class GitHubTests(unittest.TestCase):
    def setUp(self):
        self.http = FakeAPI()
        self.client = M.GitHub("example_secret", self.http)
        self.target = M.github_target("demo/book")

    def test_targets(self):
        self.assertEqual(M.github_target("https://github.com/demo/book.git/"), self.target)
        for kind, path in (("tree", "big dir"), ("blob", "big dir/a.md")):
            url = f"https://github.com/demo/book/{kind}/feature%2Fone/{path.replace(' ', '%20')}"
            target = M.github_target(url + "?plain=1#part")
            self.assertEqual(target, ("demo/book", "feature/one", path, kind == "blob"))
            self.assertEqual(target.url(), url)
        for bad in ("a/..", "a/b/x", "http://github.com/demo/book", "https://github.com@evil/a/b",
                    "https://github.com/demo/book/tree/%2e%2e", "https://github.com/demo/book/blob/main/file.png",
                    "https://github.com/demo/book/tree/main/a%2Fb", "a/b?token=secret"):
            with self.assertRaises(M.GitHubError, msg=bad):
                M.github_target(bad)

    def test_tree_and_cache(self):
        tree = self.client.tree(self.target)
        self.assertEqual(tree.rows(""), [("docs", True), ("README.md", False)])
        self.assertEqual(tree.rows("", "a b"), [("docs", True)])
        self.assertEqual(tree.rows("docs"), [("A B.md", False)])
        self.assertEqual(tree.first(self.target), "README.md")
        self.assertEqual(tree.first(self.target._replace(path="docs")), "docs/A B.md")
        self.assertEqual(tree.first(self.target._replace(blob=True, path="docs/A B.md")), "docs/A B.md")
        for _ in range(2):
            self.assertTrue(self.client.tree(self.target).document("README.md")[3]["img.png"].startswith("data:image/png;"))
        self.assertEqual(len(self.http.calls), 4)
        for request in self.http.calls:
            self.assertEqual(request.host, "api.github.com")
            self.assertEqual(request.type, "https")
            self.assertNotIn("example_secret", request.full_url)
            self.assertEqual(request.get_header("Authorization"), "Bearer example_secret")
            self.assertNotIn("Authorization", request.headers)

    def test_relative(self):
        self.assertEqual(M.github_relative("docs/guide.md", "../a%20b.md?q#here"), "a b.md")
        for href in ("../../x.md", "%2e%2e/../x.md", "..%2fx.md", "//server/x.md", "/x.md", "file:///x.md",
                     "https://evil/a.md", "..%5Cx.md", "x%00.md"):
            self.assertIsNone(M.github_relative("docs/a.md", href), href)
        tree = self.client.tree(self.target)
        with self.assertRaises(M.GitHubError):
            tree.read("../outside.md", 5)
        self.assertEqual(len(self.http.calls), 2)

    def test_token_and_diagnostics(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(M, "SETTINGS_FILE", os.path.join(tmp, "settings.json")), \
                patch.object(M, "cache_home", return_value=tmp):
            token = "example_secret"
            M.github_token(token)
            self.assertEqual(M.github_token(), token)
            if os.name != "nt":
                self.assertEqual((Path(tmp) / "github-token").stat().st_mode & 0o777, 0o600)
            self.http.open = Mock(side_effect=ValueError(token))
            with self.assertRaises(M.GitHubError) as error:
                self.client.tree(self.target)
            self.assertNotIn(token, str(error.exception))
            self.assertNotIn(token, M.diagnostics_text("test"))
            self.assertFalse((Path(tmp) / "errors.log").exists())
            M.github_token("")
            self.assertFalse(M.github_token())

    def test_rate_limits_and_redirects(self):
        for status in (403, 429, 301, 401, 404):
            self.http.open = Mock(side_effect=HTTPError("", status, "example_secret", {}, None))
            with self.assertRaisesRegex(M.GitHubError, "rate limit" if status in (403, 429) else "GitHub") as error:
                self.client.tree(self.target)
            self.assertNotIn("example_secret", str(error.exception))
        self.assertIsNone(M.NoGitHubRedirect().redirect_request(None, None, 302, "", {}, "https://evil"))

    def test_ref_with_slash(self):
        self.http.open = Mock(side_effect=[HTTPError("", 404, "", {}, None),
            io.BytesIO(b'{"tree":[{"path":"doc.md","type":"blob"}]}')])
        target = M.github_target("https://github.com/demo/book/blob/feature/one/doc.md")
        tree = self.client.tree(target)
        self.assertEqual(tree.ref, "feature/one")
        self.assertEqual(tree.first(target), "doc.md")

    def test_bad_tree_and_caps(self):
        for response in (b'{"truncated":true}', b'{}', b'not json'):
            client = M.GitHub(opener=Mock(open=Mock(return_value=io.BytesIO(response))))
            with self.assertRaises(M.GitHubError):
                client.tree(self.target._replace(ref="main"))
        tree = self.client.tree(self.target)
        for path, limit in (("README.md", 5), ("img.png", 10)):
            self.http.open = Mock(return_value=io.BytesIO(b"x" * (limit * 1024 * 1024 + 1)))
            with self.assertRaisesRegex(M.GitHubError, f"{limit} MB"):
                tree.read(path, limit)
