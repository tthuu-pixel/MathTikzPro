"""Own a separate Word instance in a process the caller can time out safely."""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path


def export_job(job_file):
    import pythoncom
    import win32com.client
    import win32process
    job = json.loads(Path(job_file).read_text(encoding='utf-8'))
    pythoncom.CoInitialize()
    word = doc = None
    try:
        existing_pids = set(win32process.EnumProcesses())
        word = win32com.client.DispatchEx('Word.Application')
        _, pid = win32process.GetWindowThreadProcessId(word.Hwnd)
        if pid in existing_pids:
            # A COM server that reused an existing process is not ours to hide/quit.
            word = None
            raise RuntimeError('Word không tạo được tiến trình riêng; giữ nguyên phiên Word đang mở.')
        Path(job['pid_file']).write_text(str(pid), encoding='ascii')
        word.AutomationSecurity = 3
        word.DisplayAlerts = 0
        word.Visible = False
        doc = word.Documents.Open(job['source'], ReadOnly=True, AddToRecentFiles=False,
                                  Visible=False, ConfirmConversions=False, UpdateLinks=0)
        doc.ExportAsFixedFormat(job['destination'], 17)
    finally:
        try:
            if doc is not None:
                doc.Close(SaveChanges=False)
        finally:
            try:
                if word is not None:
                    word.Quit()
            finally:
                pythoncom.CoUninitialize()


def terminate_owned_word(pid_file):
    """The PID is recorded by our DispatchEx worker; verify the image before cleanup."""
    if os.name != 'nt':
        return
    try:
        pid = int(Path(pid_file).read_text(encoding='ascii'))
    except (OSError, ValueError):
        return
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                                wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x1000 | 0x0001, False, pid)
    if not handle:
        return
    try:
        size = wintypes.DWORD(32768)
        path = ctypes.create_unicode_buffer(size.value)
        if kernel.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)):
            if os.path.basename(path.value).lower() == 'winword.exe':
                kernel.TerminateProcess(handle, 1)
    finally:
        kernel.CloseHandle(handle)
