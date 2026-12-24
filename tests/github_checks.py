import io
import json
import os
from unittest.mock import patch


class FakeAPI:
    def __init__(self):
        self.calls = []

    def open(self, request, timeout):
        self.calls.append(request)
        root = "https://api.github.com/repos/demo/book"
        paths = ["README.md", "docs/A B.md", "img.png", "other.txt", "../outside.md"]
        data = {
            "": b'{"default_branch":"main"}',
            "/git/trees/main?recursive=1": json.dumps({"tree": [{"path": p, "type": "blob"} for p in paths]}).encode(),
            "/contents/README.md?ref=main": b'# Welcome\n\n[Next](docs/A%20B.md#part) ![icon](img.png)\n\n<script>window.bad=true</script>',
            "/contents/docs/A%20B.md?ref=main": b'# Part',
            "/contents/img.png?ref=main": b'image',
        }
        assert request.full_url.startswith(root)
        return io.BytesIO(data[request.full_url[len(root):]])


def github_checks(M, w, folder, check, until, js, clipboard):
    w.github = M.GitHub(opener=FakeAPI())
    errors = []
    with patch.object(w, "message", errors.append):
        w.open_github("demo/book")
        check(until(lambda: w.doc.repo and w.doc.reading_ready), "GitHub README loaded " + str(errors))
        d = w.doc
        if not d.repo:
            return
        check("docs" in w.folder_nodes and "other.txt" not in w.folder_nodes, "GitHub uses folder sidebar")
        check(js(d, "return !window.bad && document.querySelector('img').src.startsWith('data:image/png')"),
              "GitHub blocks scripts and inlines images")
        w.set_editing(True)
        check(not w.editing(), "GitHub refuses edit")
        js(d, "document.querySelector('article a').click();return true")
        check(until(lambda: d.repo_path == "docs/A B.md" and d.reading_ready), "GitHub follows relative link")
        d.go(True)
        check(until(lambda: d.repo_path == "README.md" and d.reading_ready), "GitHub back")
        from comment_wiring_checks import comment_repo_checks
        comment_repo_checks(w, M, d, check, until, js, clipboard)
        dest = os.path.join(folder, "github-copy.md")
        with patch.object(w, "ask_save_name", return_value=dest):
            w.save()
        check(w.doc.path == dest and w.doc.text() == d.text() and not d.path, "GitHub saves local copy")
        check([c.note for c in w.doc.comments] == ["To whom?"], "and its comments")
        check(not errors and M.load_settings()["recent_repos"][0].endswith("/demo/book"), "GitHub recent and no errors")
