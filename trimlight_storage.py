"""Local filesystem primitives for the offline library. All paths are server-owned."""
from contextlib import contextmanager
import os
import stat


def safe_entry(info):
    if os.name == "nt":
        # Windows uses inherited ACLs, not st_mode permission bits.
        return not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
    return info.st_uid == os.getuid() and not info.st_mode & 0o077


if os.name == "nt":
    import ctypes
    from ctypes import wintypes as win
    import msvcrt
    import sys
    import time

    if sys.version_info < (3, 13):
        raise RuntimeError("Windows simulator storage requires Python 3.13+ for private directories")

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create_file = kernel.CreateFileW
    create_file.argtypes = (win.LPCWSTR, win.DWORD, win.DWORD, win.LPVOID,
                            win.DWORD, win.DWORD, win.HANDLE)
    create_file.restype = win.HANDLE
    close = kernel.CloseHandle
    close.argtypes = (win.HANDLE,)
    close.restype = win.BOOL
    move = kernel.MoveFileExW
    move.argtypes = (win.LPCWSTR, win.LPCWSTR, win.DWORD)
    move.restype = win.BOOL

    class FileInfo(ctypes.Structure):
        _fields_ = [("attributes", win.DWORD), ("created", win.FILETIME),
                    ("accessed", win.FILETIME), ("written", win.FILETIME),
                    ("volume", win.DWORD), ("high", win.DWORD), ("low", win.DWORD),
                    ("links", win.DWORD), ("index_high", win.DWORD), ("index_low", win.DWORD)]

    inspect_handle = kernel.GetFileInformationByHandle
    inspect_handle.argtypes = (win.HANDLE, ctypes.POINTER(FileInfo))
    inspect_handle.restype = win.BOOL
    GENERIC_READ = 0x80000000
    OPEN_EXISTING, OPEN_ALWAYS = 3, 4
    SHARE_READ_DELETE = 1 | 4
    OPEN_REPARSE_POINT = 0x00200000
    REPLACE_EXISTING, WRITE_THROUGH = 1, 8

    def _open(path, *, lock=False):
        # No sharing on the lock file, including no deletion while held.
        handle = create_file(str(path), GENERIC_READ, 0 if lock else SHARE_READ_DELETE,
                             None, OPEN_ALWAYS if lock else OPEN_EXISTING, OPEN_REPARSE_POINT, None)
        if handle == win.HANDLE(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            info = FileInfo()
            if not inspect_handle(handle, ctypes.byref(info)):
                raise ctypes.WinError(ctypes.get_last_error())
            if info.links != 1 or info.attributes & (stat.FILE_ATTRIBUTE_REPARSE_POINT |
                                                      stat.FILE_ATTRIBUTE_DIRECTORY):
                raise OSError("Unsafe simulator storage handle")
            return msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
        except BaseException:
            close(handle)
            raise

    def open_read(path):
        return _open(path)

    @contextmanager
    def exclusive(directory):
        path = directory.parent / ".trimlight-storage.lock"
        deadline = time.monotonic() + 10
        while True:
            try:
                fd = _open(path, lock=True)
                break
            except OSError as error:
                if getattr(error, "winerror", None) != 32 or time.monotonic() >= deadline:
                    raise
                time.sleep(0.025)
        try:
            yield
        finally:
            os.close(fd)

    def publish(source, destination, *, initial=False):
        # No COPY_ALLOWED flag. Publication must remain on the same volume.
        flags = WRITE_THROUGH
        if initial:
            # MoveFileEx cannot replace an existing directory. Under the lock,
            # rmdir only succeeds for a genuinely empty first-use directory.
            if destination.exists():
                destination.rmdir()
        else:
            flags |= REPLACE_EXISTING
        if not move(str(source), str(destination), flags):
            raise ctypes.WinError(ctypes.get_last_error())

elif os.name == "posix":
    import fcntl

    def open_read(path):
        return os.open(path, os.O_RDONLY | os.O_NOFOLLOW)

    @contextmanager
    def _directory(path):
        fd = os.open(path, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
        try:
            yield fd
        finally:
            os.close(fd)

    @contextmanager
    def exclusive(directory):
        # The stable parent also exists before the first library publication.
        with _directory(directory.parent) as parent:
            fcntl.flock(parent, fcntl.LOCK_EX)
            yield

    def publish(source, destination, *, initial=False):
        manifest = destination.name == "manifest.json"
        with _directory(destination.parent) as parent:
            if manifest:
                # All snapshot names must be durable before publishing pointers.
                os.fsync(parent)
            os.replace(source, destination)
            if initial or manifest or destination.suffix == ".legacy":
                os.fsync(parent)
else:
    raise RuntimeError("Unsupported simulator storage platform")
