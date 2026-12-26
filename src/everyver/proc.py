import contextlib
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass

WINDOWS = os.name == "nt"


class Stopped(Exception):
    pass


@dataclass
class Done:
    code: int
    stdout: str
    stderr: str
    timed_out: bool


class Processes:
    """Runs commands so that each one can be killed with everything it started."""

    def __init__(self):
        self.lock = threading.Lock()
        self.live = set()
        self.stopped = False

    def run(self, args, cwd, timeout, env=None):
        # Files, not pipes: a background child that keeps a pipe open would
        # block the read long after the script itself has exited.
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            with self.lock:
                if self.stopped:
                    raise Stopped
                tree = Tree(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=err)
                self.live.add(tree)
            timed_out = False
            try:
                tree.proc.wait(timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
            finally:
                with self.lock:
                    self.live.discard(tree)
                    tree.kill()
                    tree.close()
            if self.stopped:
                raise Stopped
            texts = []
            for file in (out, err):
                file.seek(0)
                texts.append(file.read().decode("utf-8", "replace"))
            return Done(tree.proc.returncode, *texts, timed_out)

    def stop(self):
        with self.lock:
            self.stopped = True
            for tree in self.live:
                tree.kill()


if WINDOWS:
    import ctypes
    from ctypes import wintypes

    class _Limits(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
            ("IoInfo", ctypes.c_uint64 * 6),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
    _k32.CreateJobObjectW.restype = wintypes.HANDLE
    _k32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD,
    ]
    _k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _k32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]
    _resume = ctypes.WinDLL("ntdll").NtResumeProcess
    _resume.argtypes = [wintypes.HANDLE]

    _KILL_ON_CLOSE = 0x2000
    _EXTENDED_LIMITS = 9
    _CREATE_SUSPENDED = 0x4

    class Tree:
        # taskkill /T walks parent ids, so it misses anything whose parent has
        # already exited. A job object holds on to all of them.
        def __init__(self, args, **kw):
            self.job = _k32.CreateJobObjectW(None, None)
            limits = _Limits(LimitFlags=_KILL_ON_CLOSE)
            if not self.job or not _k32.SetInformationJobObject(
                self.job, _EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits)
            ):
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                # Suspended, so it can't start a child before it is in the job.
                self.proc = subprocess.Popen(
                    args,
                    creationflags=_CREATE_SUSPENDED | subprocess.CREATE_NEW_PROCESS_GROUP,
                    **kw,
                )
            except BaseException:
                self.close()
                raise
            handle = int(self.proc._handle)
            if not _k32.AssignProcessToJobObject(self.job, handle):
                error = ctypes.WinError(ctypes.get_last_error())
                self.proc.kill()
                self.close()
                raise error
            _resume(handle)

        def kill(self):
            _k32.TerminateJobObject(self.job, 1)
            self.proc.wait()

        def close(self):
            _k32.CloseHandle(self.job)

else:

    class Tree:
        def __init__(self, args, **kw):
            self.proc = subprocess.Popen(args, start_new_session=True, **kw)

        def kill(self):
            # macOS says EPERM for a group that only has zombies left
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(self.proc.pid, signal.SIGKILL)
            self.proc.wait()

        def close(self):
            pass


def remove(folder):
    # node_modules goes past 260 characters easily
    path = "\\\\?\\" + folder if WINDOWS else folder
    for _ in range(20):
        shutil.rmtree(path, onerror=_unlock)
        if not os.path.exists(path):
            return
        # Windows lets go of a killed program's files a moment later
        time.sleep(0.1)


def _unlock(func, path, _):
    with contextlib.suppress(OSError):
        os.chmod(path, 0o700)
        func(path)
