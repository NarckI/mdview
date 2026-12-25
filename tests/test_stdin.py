"""`mdview -`: reading, naming and handing over text that is piped in. Run: python3 -m unittest discover tests"""
import base64
import codecs
import importlib.util
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from importlib.machinery import SourceFileLoader
from types import SimpleNamespace
from unittest.mock import patch

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "mdview")
loader = SourceFileLoader("mdview_stdin", SRC)
spec = importlib.util.spec_from_loader("mdview_stdin", loader)
M = importlib.util.module_from_spec(spec)
loader.exec_module(M)

try:
    import gi
    gi.require_version("Gtk", "3.0")
    GTK = True
except (ImportError, ValueError):
    GTK = False


class Naming(unittest.TestCase):
    def test_first_heading(self):
        for text, name in (("# Plan\n\ntext", "Plan"), ("Hi!\n\n## The *real* `one`\n\n# Later", "The real one"),
                           ("---\ntitle: x\n---\n\nTitle\n=====\n", "Title"), ("```sh\n# a comment\n```\n\n# Real", "Real"),
                           ("just text", "stdin"), ("", "stdin"), ("# \n\ntext", "stdin"), ("# 日本語 \U0001f600", "日本語 \U0001f600")):
            self.assertEqual(M.piped_name(text), name, text)

    def test_safe_as_a_file_name(self):
        for heading, name in ((r"What is TCP/IP\?", "What is TCP IP"), ("../../etc/passwd", "etc passwd"), ("a: b | c", "a b c"),
                              ("README.md", "README"), (".hidden", "hidden"), ("-rf", "rf"), ("CON", "stdin"), ("nul.txt", "stdin"),
                              ("Console", "Console"), ("a\u202egpj\u200b", "agpj"), ("Version 1.2", "Version 1.2"),
                              ("...", "stdin"), ("//", "stdin")):
            self.assertEqual(M.piped_name("# " + heading), name, heading)
        long = M.piped_name("# " + "word " * 100)
        self.assertTrue(40 < len(long) <= 60 and long.endswith("word"))
        self.assertEqual(len(M.piped_name("# " + "\U0001f600" * 500)), 60)

    def test_only_the_start_of_a_long_text_is_looked_at(self):
        with patch.object(M, "document_headings", wraps=M.document_headings) as look:
            self.assertEqual(M.piped_name("# Top\n\n" + "line\n" * 1000000), "Top")
            M.piped_name("x" * 100000)
        self.assertTrue(all(len(call.args[0]) <= 20000 for call in look.call_args_list))

    def test_exports_and_relative_links_start_in_the_shells_folder(self):
        doc = SimpleNamespace(path=None, untitled="Plan 1.2", shell_folder="/work")
        self.assertEqual([M.export_name(doc), M.docx_name(doc), M.pdf_name(doc)],
                         [os.path.join("/work", "Plan 1.2") + e for e in (".html", ".docx", ".pdf")])
        self.assertEqual(M.doc_folder(SimpleNamespace(path=None, shell_folder="")), M.start_dir())
        self.assertEqual(M.doc_folder(SimpleNamespace(path="/a/b.md", shell_folder="/work")), "/a")


class Decoding(unittest.TestCase):
    def test_like_a_file(self):
        for data in (b"caf\xc3\xa9\r\n", b"caf\xe9", b"\x81\x8d", codecs.BOM_UTF8 + b"x", codecs.BOM_UTF16_LE + "é\r\n".encode("utf-16-le")):
            self.assertEqual(M.decode_piped(data), M.decode_doc(data))

    def test_cut_off_in_a_character(self):
        text, fmt = M.decode_piped(codecs.BOM_UTF16_LE + "# é".encode("utf-16-le") + b"x")
        self.assertEqual((text, fmt["encoding"], fmt["bom"]), ("# é\ufffd", "utf-16-le", True))
        self.assertEqual(M.decode_piped(codecs.BOM_UTF8 + b"ab\xc3")[0], "ab\ufffd")

    def test_junk(self):
        junk = bytes(range(256)) * 50
        for marker in (b"", *M.DOC_BOMS.values()):
            text, _ = M.decode_piped(marker + junk)
            self.assertTrue(text and "\0" not in text)
            self.assertTrue(M.piped_name(text))


class Message(unittest.TestCase):
    def test_round_trip_in_order(self):
        piped = M.Piped(bytes(range(256)), os.path.abspath("x"))
        msg = M.launch_message(["a.md", piped, "b.md"])
        self.assertEqual(msg.count(b"\n"), 1)
        self.assertEqual(M.read_launch(msg)[0], [os.path.abspath("a.md"), piped, os.path.abspath("b.md")])

    def test_refused(self):
        good = {"text": base64.b64encode(b"x").decode(), "folder": ""}
        self.assertEqual(M.read_launch(json.dumps({"files": [good], "token": "", "open": True})), ([M.Piped(b"x", "")], "", True))
        for bad in (dict(good, text="%%"), dict(good, text=5), dict(good, folder="rel"), dict(good, folder=None), {"text": "eA=="},
                    {}, None, 5, ["/a.md"], {"path": "/etc/passwd"}):
            self.assertIsNone(M.read_launch(json.dumps({"files": [bad], "token": "", "open": True})), bad)

    def test_an_older_window_refuses_it(self):
        """What read_launch of 1.33 to 1.39 checks: it must not answer "ok" and lose the text."""
        files = json.loads(M.launch_message([M.Piped(b"x", "")]))["files"]
        self.assertFalse(all(isinstance(p, str) and os.path.isabs(p) for p in files))

    def test_the_largest_text_fits(self):
        self.assertLess(M.STDIN_MAX * 4 / 3 + 100000, M.LAUNCH_MAX)

    @unittest.skipIf(sys.platform == "win32", "Unix sockets")
    def test_refused_half_way(self):
        """The window stops reading and answers: that answer counts, and the socket stays that window's."""
        folder = tempfile.mkdtemp()
        try:
            path = os.path.join(folder, "s")
            _, server = M.join_instance(path, b"")

            def refuse():
                conn, _ = server.accept()
                conn.recv(100)
                conn.sendall(b"error\n")
                conn.close()
            threading.Thread(target=refuse, daemon=True).start()
            self.assertEqual(M.join_instance(path, b"x" * 20000000), ("error", None))
            server.close()
        finally:
            shutil.rmtree(folder)


@unittest.skipIf(sys.platform == "win32", "ptys and Unix sockets")
class CommandLine(unittest.TestCase):
    """The real program with real pipes. There is no display, so a launch that wants a window of its own fails."""
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY", "MDVIEW_UI", "MDVIEW_START_EDIT")}
        self.env.update(HOME=self.tmp, XDG_RUNTIME_DIR=self.tmp, XDG_CONFIG_HOME=self.tmp, XDG_CACHE_HOME=self.tmp)

    def run_cli(self, *args, **kw):
        return subprocess.run([sys.executable, SRC, *args], cwd=self.tmp, env=self.env, capture_output=True, timeout=60, **kw)

    def window(self, count=1):
        """Stand in for the open window; returns the list its jobs come in."""
        with patch.dict(os.environ, self.env, clear=True):
            _, server = M.join_instance(M.instance_path("gtk"), b"")
        self.addCleanup(server.close)
        jobs = []

        def loop():
            for _ in range(count):
                conn, _ = server.accept()
                with conn:
                    data = bytearray()
                    while not data.endswith(b"\n"):
                        data += conn.recv(1 << 20)
                    reply, job = M.answer_launch(data, False)
                    jobs.append(job[0])
                    conn.sendall(reply)
        threading.Thread(target=loop, daemon=True).start()
        return jobs

    def test_nothing_to_show(self):
        for data in (b"", b" \n\t\n", codecs.BOM_UTF8):
            r = self.run_cli("-", input=data)
            self.assertEqual((r.returncode, r.stderr), (1, b"mdview: standard input was empty\n"))
        r = self.run_cli("--qt", "-n", "-", input=b"")
        self.assertEqual((r.returncode, r.stderr), (1, b"mdview: standard input was empty\n"))

    def test_no_standard_input(self):
        r = subprocess.run(["sh", "-c", 'exec "$0" "$1" - <&-', sys.executable, SRC], env=self.env, capture_output=True, timeout=60)
        self.assertEqual((r.returncode, r.stderr), (1, b"mdview: there is no standard input to read\n"))
        with patch.object(M.sys, "stdin", None):
            self.assertEqual(M.read_stdin(), (None, "there is no standard input to read"))

    def test_unreadable_standard_input(self):
        with open(os.path.join(self.tmp, "only-written"), "wb") as f:
            r = self.run_cli("-", stdin=f)
        self.assertEqual((r.returncode, r.stderr), (1, b"mdview: could not read standard input: Bad file descriptor\n"))

    def test_an_endless_pipe_stops(self):
        with open("/dev/zero", "rb") as zero:
            r = self.run_cli("-", stdin=zero)
        self.assertEqual(r.returncode, 1)
        self.assertIn(b"over 64 MB", r.stderr)

    @unittest.skipUnless(GTK, "needs GTK")
    def test_reaches_the_open_window_whole_and_in_order(self):
        jobs = self.window()
        data = os.urandom(5 << 20)
        r = self.run_cli("a.md", "-", "./-", "-", "b.md", input=data)
        self.assertEqual((r.returncode, r.stderr), (0, b""))
        path = lambda name: os.path.join(self.tmp, name)
        self.assertEqual(jobs, [[path("a.md"), M.Piped(data, self.tmp), path("-"), path("b.md")]])
        left = [f for _, _, files in os.walk(self.tmp) for f in files]
        self.assertTrue(all(f.endswith((".sock", ".lock", ".log")) for f in left), left)

    @unittest.skipUnless(GTK, "needs GTK")
    def test_the_other_files_open_without_it(self):
        jobs = self.window()
        r = self.run_cli("a.md", "-", input=b"")
        self.assertEqual((r.returncode, r.stderr, jobs), (0, b"mdview: standard input was empty\n", [[os.path.join(self.tmp, "a.md")]]))

    @unittest.skipUnless(GTK, "needs GTK")
    def test_standard_input_is_left_alone_without_a_dash(self):
        jobs = self.window(2)
        for args in ((), ("a.md",)):
            read, write = os.pipe()   # nothing is written and it stays open: reading it would hang
            try:
                self.assertEqual(self.run_cli(*args, stdin=read).returncode, 0)
            finally:
                os.close(read)
                os.close(write)
        self.assertEqual(jobs, [[], [os.path.join(self.tmp, "a.md")]])

    @unittest.skipUnless(GTK, "needs GTK")
    def test_slow_and_non_blocking_pipes(self):
        jobs = self.window()
        read, write = os.pipe()
        os.set_blocking(read, False)
        p = subprocess.Popen([sys.executable, SRC, "-"], cwd=self.tmp, env=self.env, stdin=read, stderr=subprocess.PIPE)
        os.close(read)
        for part in (b"# One\n", b"two\n", b"three"):
            time.sleep(0.4)
            os.write(write, part)
        os.close(write)
        self.assertEqual(p.communicate(timeout=30)[1], b"")
        self.assertEqual((p.returncode, jobs), (0, [[M.Piped(b"# One\ntwo\nthree", self.tmp)]]))

    def on_terminal(self, *args):
        import pty
        master, slave = pty.openpty()
        p = subprocess.Popen([sys.executable, SRC, *args], cwd=self.tmp, env=self.env, stdin=slave, stderr=subprocess.PIPE,
                             start_new_session=True)
        os.close(slave)
        self.addCleanup(os.close, master)
        return p, master

    @unittest.skipUnless(GTK, "needs GTK")
    def test_a_terminal_gets_a_hint(self):
        jobs = self.window()
        p, master = self.on_terminal("-")
        self.assertIn(b"Ctrl+D", p.stderr.readline())
        os.write(master, b"# Typed\n\x04")
        self.assertEqual(p.communicate(timeout=30)[1], b"")
        self.assertEqual((p.returncode, jobs), (0, [[M.Piped(b"# Typed\n", self.tmp)]]))

    def test_ctrl_c_on_a_terminal(self):
        p, master = self.on_terminal("-")
        p.stderr.readline()
        time.sleep(0.2)
        p.send_signal(signal.SIGINT)
        self.assertEqual((p.communicate(timeout=30)[1], p.returncode), (b"", 130))

    def test_convert_and_export_keep_their_own_meaning(self):
        r = self.run_cli("--export-docx", "-", input=b"# x")
        self.assertEqual(r.returncode, 1)
        self.assertIn(b"No such file", r.stderr)

    def test_help(self):
        self.assertIn("| mdview -\n", M.USAGE)


if __name__ == "__main__":
    unittest.main()
