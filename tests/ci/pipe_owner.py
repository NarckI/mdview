"""Windows only: does pipe_users in src/mdview work, for mdview's own kind of pipe and for one with another owner?

    python tests/ci/pipe_owner.py

Needs PySide6. Nothing runs it by itself: it is for a temporary workflow on windows-latest, whose user is an administrator
and so may give a pipe another owner. Prints what it finds and exits 0 only if everything is as foreign_server expects."""
import ctypes
import importlib.machinery
import importlib.util
import os
import sys

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "src", "mdview")
loader = importlib.machinery.SourceFileLoader("mdview_app", SRC)
M = importlib.util.module_from_spec(importlib.util.spec_from_loader("mdview_app", loader))
loader.exec_module(M)
bad = []


def check(ok, what):
    print(("PASS " if ok else "FAIL ") + what, flush=True)
    if not ok:
        bad.append(what)


def users(handle):
    try:
        return M.pipe_users(handle)
    except Exception as e:
        return repr(e)


def made_for(sid, name):
    """A pipe whose owner is sid, made with Windows' own functions, and a handle connected to it."""
    kernel, advapi = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("advapi32", use_last_error=True)

    class Attributes(ctypes.Structure):
        _fields_ = [("size", ctypes.c_ulong), ("descriptor", ctypes.c_void_p), ("inherit", ctypes.c_int)]
    descriptor = ctypes.c_void_p()
    if not advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW("O:%sD:(A;;GA;;;WD)" % sid, 1, ctypes.byref(descriptor), None):
        raise ctypes.WinError(ctypes.get_last_error())
    attributes = Attributes(ctypes.sizeof(Attributes), descriptor, 0)
    kernel.CreateNamedPipeW.restype = kernel.CreateFileW.restype = ctypes.c_void_p
    server = kernel.CreateNamedPipeW(name, 3, 0, 5, 4096, 4096, 0, ctypes.byref(attributes))
    if server == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    client = kernel.CreateFileW(name, 0xC0000000, 0, None, 3, 0, None)
    if client == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    return client


def main():
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    app = QCoreApplication([])
    server = QLocalServer(app)
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)   # as join_instance_qt does
    name = "mdview-probe-%d" % os.getpid()
    check(server.listen(name), "the pipe is made")
    s = QLocalSocket()
    s.connectToServer(name)
    check(s.waitForConnected(3000), "and connected to")
    handle = int(s.socketDescriptor())
    print("handle", handle, "users", users(handle))
    check(M.foreign_server(handle) is False, "mdview's own pipe is the user's")
    check(M.foreign_server(-1) is True and M.foreign_server(0) is True, "no handle is foreign")
    with open(SRC, "rb") as f:
        import msvcrt
        check(M.foreign_server(msvcrt.get_osfhandle(f.fileno())) is True, "a file is foreign")
    try:
        other = made_for("BA", r"\\.\pipe\%s-other" % name)   # BA: the group of administrators
    except OSError as e:
        check(False, "a pipe with another owner could not be made: %r" % e)
    else:
        print("other owner", users(other))
        check(isinstance(users(other), tuple) and M.foreign_server(other) is True, "a pipe with another owner is foreign")
    print("%d failure(s)" % len(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main() if os.name == "nt" else "Windows only")
