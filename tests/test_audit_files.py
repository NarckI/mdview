"""Regression tests from the 2026-12 audit: files, settings, conversion and the command line.
Run: python3 -m unittest discover tests"""
import importlib.machinery
import importlib.util
import os
import re
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "mdview")
_loader = importlib.machinery.SourceFileLoader("mdview_audit_files", SRC)
_spec = importlib.util.spec_from_loader("mdview_audit_files", _loader)
M = importlib.util.module_from_spec(_spec)
_loader.exec_module(M)

W = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
     'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
     'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"')
O = " ".join(f'xmlns:{k}="urn:oasis:names:tc:opendocument:xmlns:{v}:1.0"' for k, v in (
    ("office", "office"), ("text", "text"), ("table", "table"), ("style", "style"))) + (
    ' xmlns:xlink="http://www.w3.org/1999/xlink"')
MONO = '<w:rFonts w:ascii="Courier New"/>'


def para(text, props="", run=""):
    return f'<w:p><w:pPr>{props}</w:pPr><w:r><w:rPr>{run}</w:rPr><w:t xml:space="preserve">{text}</w:t></w:r></w:p>'


def rels(*rows):
    return ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + "".join(
        f'<Relationship Id="{i}" Type="x" Target="{t}"{" TargetMode=" + chr(34) + "External" + chr(34) if ext else ""}/>'
        for i, t, ext in rows) + "</Relationships>")


class Scratch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        for name, value in (("cache_home", lambda: self.path("cache")), ("SETTINGS_FILE", self.path("cfg", "settings.json")),
                            ("CONFIG", self.path("cfg", "theme")), ("REPO_FILE", self.path("cfg", "repo"))):
            patch = mock.patch.object(M, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        os.mkdir(self.path("cfg"))

    def path(self, *names):
        return os.path.join(self.dir, *names)

    def put(self, name, data):
        with open(self.path(*name.split("/")), "wb") as f:
            f.write(data if isinstance(data, bytes) else data.encode())
        return self.path(*name.split("/"))

    def get(self, name):
        with open(self.path(*name.split("/")), "rb") as f:
            return f.read()

    def docx(self, body, name="t.docx", **parts):
        with zipfile.ZipFile(self.path(name), "w") as z:
            z.writestr("word/document.xml", f"<w:document {W}><w:body>{body}</w:body></w:document>")
            for part, data in parts.pop("parts", {}).items():
                z.writestr(part, data)
        return self.path(name)

    def odt(self, body, styles=""):
        with zipfile.ZipFile(self.path("t.odt"), "w") as z:
            z.writestr("content.xml", f"<office:document-content {O}><office:automatic-styles>{styles}"
                       f"</office:automatic-styles><office:body><office:text>{body}</office:text></office:body>"
                       "</office:document-content>")
        return M.convert_to_markdown(self.path("t.odt"))


class Saving(Scratch):
    def test_long_names(self):
        for name in ("n" * 252 + ".md", "日" * 84 + ".md"):
            path = self.put(name, "old")
            M.write_doc(path, "new", M.DEFAULT_FMT)
            self.assertEqual(self.get(name), b"new")

    @unittest.skipIf(not hasattr(os, "geteuid") or os.geteuid() == 0, "needs file permissions")
    def test_read_only_file(self):
        path = self.put("ro.md", "old")
        os.chmod(path, 0o444)
        with self.assertRaises(PermissionError):
            M.write_doc(path, "new", M.DEFAULT_FMT)
        self.assertEqual(self.get("ro.md"), b"old")

    @unittest.skipIf(not hasattr(os, "geteuid") or os.geteuid() == 0, "needs file permissions")
    def test_own_read_only_files_are_still_replaced(self):
        M.save_settings({"wrap": False})
        history, store = M.ReadingHistory(), M.CommentStore()
        history.toggle("/a", 1, "x")
        comment = M.Comment(1, 0, 1, "q", "note", "q")
        self.assertTrue(store.save("/a", [comment]))
        for name in ("settings.json", "reading.json", "comments.json"):
            os.chmod(self.path("cfg", name), 0o444)
        M.save_settings({"wrap": True}, keys=["wrap"])
        history.toggle("/a", 2, "y")
        self.assertTrue(store.save("/b", [comment]))
        self.assertTrue(M.load_settings()["wrap"])
        self.assertEqual(M.ReadingHistory().bookmarks, {"/a": {1: "x", 2: "y"}})
        self.assertEqual(len(store.load("/b")), 1)

    def test_export_with_undecodable_name(self):
        M.write_doc(self.path("x.html"), M.export_html("text", "caf\udce9.md"), M.DEFAULT_FMT)
        self.assertIn(b"<title>caf?.md</title>", self.get("x.html"))


class State(Scratch):
    def test_empty_config_variable(self):
        with mock.patch.dict(os.environ, XDG_CONFIG_HOME=""), mock.patch.object(M.sys, "platform", "linux"):
            self.assertEqual(M.config_home(), os.path.expanduser("~/.config"))

    def test_damaged_files(self):
        self.put("cfg/theme", b"\xff\xfe\x80")
        self.assertEqual(M.load_theme(), "auto")
        self.put("cfg/repo", b"/caf\xe9")
        with mock.patch.dict(os.environ, MDVIEW_REPO=""):
            M.repo_source()
        reopen = self.put("cfg/reopen.json", '{"files": 5, "until": 9e12}')
        self.assertEqual(M.take_reopen(reopen), ([], 0))
        self.put("cfg/settings.json", "[" * 100000)
        self.assertEqual(M.load_settings(), M.clean_settings({}))
        self.put("cfg/reading.json", "[" * 100000)
        self.assertEqual(M.ReadingHistory().bookmarks, {})

    def test_keys_that_grow_in_upper_case(self):
        self.assertEqual(M.norm_key("ctrl+ß"), "Ctrl+ß")
        self.assertEqual(M.norm_key("ctrl+é"), "Ctrl+É")
        shortcuts, _ = M.assign_key({}, "save", [M.norm_key("ctrl+ß")])
        self.assertEqual(M.clean_settings({"shortcuts": shortcuts})["shortcuts"], {"save": ["Ctrl+ß"]})

    def test_settings_of_two_windows(self):
        one, two = M.load_settings(), M.load_settings()
        one["shortcuts"] = {"save": ["F2"]}
        M.save_settings(one, keys=["shortcuts"])
        two["wrap"] = False
        M.save_settings(two, keys=["wrap"])
        saved = M.load_settings()
        self.assertEqual((saved["shortcuts"], saved["wrap"]), ({"save": ["F2"]}, False))

    def test_settings_link(self):
        real = self.put("dotfiles.json", "{}")
        os.symlink(real, M.SETTINGS_FILE)
        M.save_settings(dict(M.load_settings(), wrap=False))
        self.assertTrue(os.path.islink(M.SETTINGS_FILE))
        self.assertFalse(M.load_settings(real)["wrap"])

    def test_bookmarks_of_two_windows(self):
        one, two = M.ReadingHistory(), M.ReadingHistory()
        one.toggle("/a", 1, "first")
        two.save()   # a scroll position, or the window closing
        self.assertEqual(M.ReadingHistory().bookmarks, {"/a": {1: "first"}})
        two.toggle("/a", 2, "second")
        self.assertEqual(M.ReadingHistory().bookmarks, {"/a": {1: "first", 2: "second"}})
        one.clear_bookmarks("/a")
        two.save()
        self.assertEqual(M.ReadingHistory().bookmarks, {})

    def test_bookmark_kept_when_it_cannot_be_stored(self):
        history = M.ReadingHistory()
        history.save()
        with mock.patch.object(M, "write_atomic", side_effect=OSError("full")):
            history.toggle("/a", 1, "x")
            history.save()
        history.save()
        self.assertEqual(M.ReadingHistory().bookmarks, {"/a": {1: "x"}})

    def test_mdown_is_markdown_everywhere(self):
        self.assertEqual(M.link_action("file", "/x.mdown"), "md")
        self.put("x.mdown", "")
        self.assertIn(("x.mdown", False), M.scan_folder(self.dir)[0])


class Converting(Scratch):
    def shown(self, text):
        """What the converted paragraph looks like in the preview."""
        text = M.convert_to_markdown(self.docx(para("before") + para(text) + para("after")))
        return M.render_body(text)

    def test_plain_text_stays_plain(self):
        for text in ("#1 reason", "#tag", "=====", "===", "~~~", "a ~~b~~ c", "$x$", "costs 5$ or (6$)", "$$x$$", "--"):
            with self.subTest(text):
                body = self.shown(text)
                self.assertNotRegex(body, r"<h\d|<del|math|<pre|<hr")
                plain = M.htmlmod.unescape(re.sub(r"<[^>]+>", "", body))
                self.assertEqual(plain.split(), ["before", *text.split(), "after"])

    def test_line_after_a_break(self):
        for text in ("=", "===", "-", "--", "# x", "#x"):
            for props in ("", '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>'):
                with self.subTest(text, list=bool(props)):
                    text_ = M.convert_to_markdown(self.docx(
                        f"<w:p><w:pPr>{props}</w:pPr><w:r><w:t>line</w:t><w:br/><w:t>{text}</w:t></w:r></w:p>"))
                    self.assertNotRegex(M.render_body(text_), r"<h\d")

    def test_code_with_a_pipe_in_a_table(self):
        cells = "".join(f"<w:tc>{para(t, run=MONO)}</w:tc>" for t in ("ls | wc", "a|b*c*&lt;d&gt;", "plain"))
        body = M.render_body(M.convert_to_markdown(self.docx(f"<w:tbl><w:tr>{cells}</w:tr></w:tbl>")))
        found = [M.htmlmod.unescape(c) for c in re.findall(r"<code>(.*?)</code>", body)]
        self.assertEqual(found, ["ls | wc", "a|b*c*<d>", "plain"])

    def test_footnote_links_and_fragments(self):
        link = '<w:p><w:hyperlink r:id="rId1"{}><w:r><w:t>{}</w:t></w:r></w:hyperlink>{}</w:p>'
        text = M.convert_to_markdown(self.docx(
            link.format(' w:anchor="part"', "doc", '<w:r><w:footnoteReference w:id="1"/></w:r>'), parts={
                "word/_rels/document.xml.rels": rels(("rId1", "https://doc/", True)),
                "word/_rels/footnotes.xml.rels": rels(("rId1", "https://note/", True)),
                "word/footnotes.xml": f'<w:footnotes {W}><w:footnote w:id="1">{link.format("", "note", "")}'
                                      "</w:footnote></w:footnotes>"}))
        self.assertIn("[doc](https://doc/#part)", text)
        self.assertIn("[note](https://note/)", text)

    def test_word_round_trip_keeps_numbers_and_note_links(self):
        source = "5. five\n6. six\n\npara[^1]\n\n7. seven\n\n[doc](http://doc/)\n\n[^1]: [a](http://a/) [b](http://b/) [c](http://c/)\n"
        with open(self.path("t.docx"), "wb") as f:
            f.write(M.export_docx(source, "t", None))
        text = M.convert_to_markdown(self.path("t.docx"))
        for part in ("5. five\n6. six\n", "7. seven\n", "[doc](http://doc/)", "[a](http://a/) [b](http://b/) [c](http://c/)"):
            self.assertIn(part, text)

    def test_odt_merged_cells(self):
        def cell(text, more=""):
            return f"<table:table-cell{more}><text:p>{text}</text:p></table:table-cell>"
        for covered in ("<table:covered-table-cell/>" * 2, '<table:covered-table-cell table:number-columns-repeated="2"/>', ""):
            text = self.odt("<table:table><table:table-row>" + cell("AB", ' table:number-columns-spanned="3"') + covered
                            + cell("D") + "</table:table-row><table:table-row>" + "".join(map(cell, "abcd"))
                            + "</table:table-row></table:table>")
            self.assertEqual(text, "| AB |   |   | D |\n| --- | --- | --- | --- |\n| a | b | c | d |\n")

    def test_odt_relative_links(self):
        text = self.odt('<text:p><text:a xlink:href="../other.md">a</text:a> <text:a xlink:href="../../up.md">b</text:a> '
                        '<text:a xlink:href="https://x/../y">c</text:a></text:p>')
        self.assertEqual(text, "[a](other.md) [b](../up.md) [c](https://x/../y)\n")

    def test_odt_list_numbers(self):
        def items(*texts):
            return "".join(f"<text:list-item><text:p>{t}</text:p></text:list-item>" for t in texts)
        style = ('<text:list-style style:name="L"><text:list-level-style-number text:level="1" style:num-format="1" '
                 'text:start-value="4"/><text:list-level-style-number text:level="2" style:num-format="1"/></text:list-style>')
        nested = f"<text:list-item><text:p>x</text:p><text:list>{items('n', 'm')}</text:list></text:list-item>"
        text = self.odt(f'<text:list xml:id="a" text:style-name="L">{items("d", "e")}</text:list><text:p>p</text:p>'
                        f'<text:list text:style-name="L" text:continue-list="a">{items("f")}{nested}{nested}</text:list><text:p>p</text:p>'
                        f'<text:list text:style-name="L" text:continue-numbering="true">{items("i")}</text:list><text:p>p</text:p>'
                        f'<text:list text:style-name="L">{items("new")}</text:list>', style)
        self.assertEqual(re.findall(r"(\d+)\. (\w+)", text), [
            ("4", "d"), ("5", "e"), ("6", "f"), ("7", "x"), ("1", "n"), ("2", "m"), ("8", "x"), ("1", "n"), ("2", "m"),
            ("9", "i"), ("4", "new")])

    def test_damaged_documents(self):
        deep = "<w:sdt><w:sdtContent>" * 3000 + "</w:sdtContent></w:sdt>" * 3000
        for body in (para("x", '<w:numPr><w:ilvl w:val="x"/><w:numId w:val="1"/></w:numPr>'), deep):
            with self.assertRaises(M.ConvertError):
                M.convert_to_markdown(self.docx(body))
        with zipfile.ZipFile(self.path("t.docx"), "w") as z:
            z.writestr("word/document.xml", '<?xml version="1.0" encoding="nope"?><a/>')
        with self.assertRaises(M.ConvertError):
            M.convert_to_markdown(self.path("t.docx"))
        with zipfile.ZipFile(self.path("t.docx"), "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("word/document.xml", "hello world " * 200)
        data = bytearray(self.get("t.docx"))
        data[50:70] = b"\xff" * 20
        with self.assertRaises(M.ConvertError):
            M.convert_to_markdown(self.put("t.docx", bytes(data)))

    def test_absurd_spans(self):
        text = M.convert_to_markdown(self.docx('<w:tbl><w:tr><w:tc><w:tcPr><w:gridSpan w:val="3000000"/></w:tcPr>'
                                               f'{para("x")}</w:tc><w:tc>{para("y")}</w:tc></w:tr></w:tbl>'))
        self.assertLess(len(text), 10000)
        self.assertLess(len(self.odt('<text:p>a<text:s text:c="30000000"/>b</text:p>')), 10000)

    def picture(self, name, data):
        return self.docx('<w:p><w:r><w:drawing><a:blip r:embed="rId9"/></w:drawing></w:r></w:p>', name, parts={
            "word/_rels/document.xml.rels": rels(("rId9", "media/image1.png", False)), "word/media/image1.png": data})

    def test_images_of_another_document_stay(self):
        src = self.picture("report.docx", b"first")
        dest, count = M.convert_file(src)
        self.assertEqual(count, 1)
        os.rename(dest, self.path("final.md"))   # its image is still in report_media
        dest, count = M.convert_file(self.picture("report.docx", b"second"))
        self.assertEqual(self.get("report_media/image1.png"), b"first")
        self.assertEqual((self.get("report_media2/image1.png"), count), (b"second", 1))
        self.assertIn(b"(report_media2/image1.png)", self.get("report.md"))
        M.convert_file(self.picture("report.docx", b"third"), dest)   # replacing report.md uses its usual folder
        self.assertEqual(self.get("report_media/image1.png"), b"third")


class CommandLine(Scratch):
    def run_it(self, *args, **env):
        env = dict(os.environ, XDG_CONFIG_HOME=self.path("cfg"), XDG_CACHE_HOME=self.path("cache"), **env)
        return subprocess.run([sys.executable, "-B", SRC, *args], capture_output=True, cwd=self.dir, env=env, timeout=60)

    def test_never_writes_over_the_source(self):
        src = self.docx(para("x"))
        before = self.get("t.docx")
        self.assertEqual(self.run_it("--convert", src, "-o", src, "--force").returncode, 1)
        self.assertEqual(self.get("t.docx"), before)

    def test_wrong_arguments(self):
        self.docx(para("x"))
        for args in (["t.docx", "out.md"], ["t.docx", "--outptu", "x.md"], ["t.docx", "-o"], ["-x"]):
            with self.subTest(args):
                self.assertEqual(self.run_it("--convert", *args).returncode, 2)
                self.assertFalse(os.path.exists(self.path("t.md")))

    def test_output_that_the_terminal_cannot_show(self):
        self.docx(para("😀"))
        r = self.run_it("--convert", "t.docx", "-o", "-", PYTHONIOENCODING="cp1252")
        self.assertEqual((r.returncode, r.stdout.decode()), (0, "😀\n"))
        self.docx(para("x"), "😀.docx")
        r = self.run_it("--convert", "😀.docx", PYTHONIOENCODING="cp1252")
        self.assertEqual((r.returncode, r.stderr), (0, b""))

    @unittest.skipIf(not hasattr(os, "geteuid") or os.geteuid() == 0, "needs file permissions")
    def test_set_repo_without_access(self):
        os.chmod(self.path("cfg"), 0o555)
        r = self.run_it("--set-repo", os.path.dirname(os.path.dirname(SRC)))
        self.assertEqual(r.returncode, 1)
        self.assertNotIn(b"Traceback", r.stderr)


if __name__ == "__main__":
    unittest.main()
