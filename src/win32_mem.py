# -*- coding: utf-8 -*-
"""Pure ctypes Win32 memory access & AOB pattern scanner for 64-bit Windows."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import struct
from typing import Optional

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)

PROCESS_VM_READ = 0x0010
PROCESS_VM_WRITE = 0x0020
PROCESS_VM_OPERATION = 0x0008
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_ACCESS = (
    PROCESS_VM_READ | PROCESS_VM_WRITE | PROCESS_VM_OPERATION | PROCESS_QUERY_INFORMATION
)
PROCESS_READ_ACCESS = PROCESS_VM_READ | PROCESS_QUERY_INFORMATION

TH32CS_SNAPPROCESS = 0x00000002
TH32CS_SNAPMODULE = 0x00000008
TH32CS_SNAPMODULE32 = 0x00000010
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
MAX_PATH = 260
MAX_MODULE_NAME32 = 255
STILL_ACTIVE = 259


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * MAX_PATH),
    ]


class MODULEENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("th32ModuleID", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("GlblcntUsage", wintypes.DWORD),
        ("ProccntUsage", wintypes.DWORD),
        ("modBaseAddr", ctypes.c_void_p),
        ("modBaseSize", wintypes.DWORD),
        ("hModule", wintypes.HMODULE),
        ("szModule", wintypes.WCHAR * (MAX_MODULE_NAME32 + 1)),
        ("szExePath", wintypes.WCHAR * MAX_PATH),
    ]


kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32FirstW.restype = wintypes.BOOL
kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32NextW.restype = wintypes.BOOL
kernel32.Module32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MODULEENTRY32W)]
kernel32.Module32FirstW.restype = wintypes.BOOL
kernel32.Module32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MODULEENTRY32W)]
kernel32.Module32NextW.restype = wintypes.BOOL
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
kernel32.GetExitCodeProcess.restype = wintypes.BOOL
kernel32.ReadProcessMemory.argtypes = [
    wintypes.HANDLE,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.c_size_t,
    ctypes.POINTER(ctypes.c_size_t),
]
kernel32.ReadProcessMemory.restype = wintypes.BOOL
kernel32.WriteProcessMemory.argtypes = [
    wintypes.HANDLE,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.c_size_t,
    ctypes.POINTER(ctypes.c_size_t),
]
kernel32.WriteProcessMemory.restype = wintypes.BOOL

user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short


def find_pid_by_name(exe_name: str) -> Optional[int]:
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == INVALID_HANDLE_VALUE:
        return None
    target = exe_name.lower()
    try:
        pe = PROCESSENTRY32W()
        pe.dwSize = ctypes.sizeof(pe)
        if not kernel32.Process32FirstW(snap, ctypes.byref(pe)):
            return None
        while True:
            if pe.szExeFile.lower() == target:
                return int(pe.th32ProcessID)
            if not kernel32.Process32NextW(snap, ctypes.byref(pe)):
                break
    finally:
        kernel32.CloseHandle(snap)
    return None


def get_module_info(pid: int, module_name: str) -> Optional[tuple[int, int, str]]:
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPMODULE | TH32CS_SNAPMODULE32, pid)
    if not snap or snap == INVALID_HANDLE_VALUE:
        return None
    target = module_name.lower()
    try:
        me = MODULEENTRY32W()
        me.dwSize = ctypes.sizeof(me)
        if not kernel32.Module32FirstW(snap, ctypes.byref(me)):
            return None
        while True:
            if me.szModule.lower() == target:
                base = int(me.modBaseAddr or 0)
                return base, int(me.modBaseSize), str(me.szExePath)
            if not kernel32.Module32NextW(snap, ctypes.byref(me)):
                break
    finally:
        kernel32.CloseHandle(snap)
    return None


def compile_pattern(pattern: str) -> tuple[bytes, bytes]:
    tokens = pattern.strip().split()
    pat = bytearray()
    mask = bytearray()
    for t in tokens:
        if t in ("?", "??"):
            pat.append(0)
            mask.append(0)
        else:
            pat.append(int(t, 16))
            mask.append(1)
    return bytes(pat), bytes(mask)


def find_pattern_in_bytes(data: bytes, pattern: str, start: int = 0) -> list[int]:
    pat, mask = compile_pattern(pattern)
    n = len(pat)
    if n == 0 or len(data) < n:
        return []
    # Find longest contiguous fixed anchor slice for fast C-speed bytes.find
    best_s = 0
    best_l = 0
    cur_s = 0
    cur_l = 0
    for i, m in enumerate(mask):
        if m:
            if cur_l == 0:
                cur_s = i
            cur_l += 1
            if cur_l > best_l:
                best_l = cur_l
                best_s = cur_s
        else:
            cur_l = 0
    if best_l == 0:
        return []
    anchor = pat[best_s : best_s + best_l]
    hits: list[int] = []
    pos = max(0, start)
    limit = len(data) - n
    while True:
        idx = data.find(anchor, pos + best_s)
        if idx < 0:
            break
        cand = idx - best_s
        if cand > limit:
            break
        pos = cand + 1
        ok = True
        for i in range(n):
            if mask[i] and data[cand + i] != pat[i]:
                ok = False
                break
        if ok:
            hits.append(cand)
    return hits


def resolve_rip_from_bytes(data: bytes, base_rva: int, match_off: int, disp_off: int, insn_len: int) -> int:
    disp = struct.unpack_from("<i", data, match_off + disp_off)[0]
    return base_rva + match_off + insn_len + disp


class ProcessMemory:
    def __init__(self, pid: int, handle: int, base: int, size: int, exe_path: str = ""):
        self.pid = pid
        self.handle = handle
        self.base = base
        self.size = size
        self.exe_path = exe_path

    @classmethod
    def open_by_name(cls, exe_name: str, read_only: bool = False) -> Optional["ProcessMemory"]:
        pid = find_pid_by_name(exe_name)
        if not pid:
            return None
        access = PROCESS_READ_ACCESS if read_only else PROCESS_ACCESS
        h = kernel32.OpenProcess(access, False, pid)
        if not h:
            return None
        mod = get_module_info(pid, exe_name)
        if not mod:
            kernel32.CloseHandle(h)
            return None
        base, size, exe_path = mod
        return cls(pid, int(h), base, size, exe_path)

    def close(self) -> None:
        if self.handle:
            kernel32.CloseHandle(self.handle)
            self.handle = 0

    def is_alive(self) -> bool:
        if not self.handle:
            return False
        code = wintypes.DWORD(0)
        if not kernel32.GetExitCodeProcess(self.handle, ctypes.byref(code)):
            return False
        return code.value == STILL_ACTIVE

    def read_bytes(self, addr: int, size: int) -> Optional[bytes]:
        if not self.handle or addr < 0x10000 or size <= 0:
            return None
        buf = (ctypes.c_ubyte * size)()
        read = ctypes.c_size_t(0)
        ok = kernel32.ReadProcessMemory(
            self.handle, ctypes.c_void_p(addr), buf, size, ctypes.byref(read)
        )
        if not ok or read.value != size:
            return None
        return bytes(buf)

    def write_bytes(self, addr: int, data: bytes) -> bool:
        if not self.handle or addr < 0x10000 or not data:
            return False
        buf = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
        written = ctypes.c_size_t(0)
        ok = kernel32.WriteProcessMemory(
            self.handle, ctypes.c_void_p(addr), buf, len(data), ctypes.byref(written)
        )
        return bool(ok and written.value == len(data))

    def read_u8(self, addr: int) -> Optional[int]:
        b = self.read_bytes(addr, 1)
        return b[0] if b is not None else None

    def read_i32(self, addr: int) -> Optional[int]:
        b = self.read_bytes(addr, 4)
        return struct.unpack("<i", b)[0] if b is not None else None

    def read_u32(self, addr: int) -> Optional[int]:
        b = self.read_bytes(addr, 4)
        return struct.unpack("<I", b)[0] if b is not None else None

    def read_i64(self, addr: int) -> Optional[int]:
        b = self.read_bytes(addr, 8)
        return struct.unpack("<q", b)[0] if b is not None else None

    def read_u64(self, addr: int) -> Optional[int]:
        b = self.read_bytes(addr, 8)
        return struct.unpack("<Q", b)[0] if b is not None else None

    def read_f32(self, addr: int) -> Optional[float]:
        b = self.read_bytes(addr, 4)
        return struct.unpack("<f", b)[0] if b is not None else None

    def read_f64(self, addr: int) -> Optional[float]:
        b = self.read_bytes(addr, 8)
        return struct.unpack("<d", b)[0] if b is not None else None

    def write_u8(self, addr: int, val: int) -> bool:
        return self.write_bytes(addr, struct.pack("<B", val & 0xFF))

    def write_i32(self, addr: int, val: int) -> bool:
        return self.write_bytes(addr, struct.pack("<i", int(val)))

    def write_u32(self, addr: int, val: int) -> bool:
        return self.write_bytes(addr, struct.pack("<I", int(val) & 0xFFFFFFFF))

    def write_f32(self, addr: int, val: float) -> bool:
        return self.write_bytes(addr, struct.pack("<f", float(val)))

    def write_f64(self, addr: int, val: float) -> bool:
        return self.write_bytes(addr, struct.pack("<d", float(val)))

    def read_cstr(self, addr: int, max_len: int = 128) -> Optional[str]:
        if addr < 0x10000:
            return None
        b = self.read_bytes(addr, max_len)
        if b is None:
            # try shorter chunks near page boundary
            out = bytearray()
            for i in range(max_len):
                ch = self.read_bytes(addr + i, 1)
                if ch is None:
                    return None
                if ch[0] == 0:
                    break
                out.append(ch[0])
            b = bytes(out)
        else:
            nul = b.find(b"\x00")
            if nul >= 0:
                b = b[:nul]
        try:
            return b.decode("utf-8")
        except UnicodeDecodeError:
            return b.decode("ascii", errors="ignore")

    def read_pe_text_section(self) -> Optional[tuple[int, bytes]]:
        hdr = self.read_bytes(self.base, 0x1000)
        if not hdr or hdr[:2] != b"MZ":
            return None
        pe_off = struct.unpack_from("<I", hdr, 0x3C)[0]
        if pe_off + 0x108 > len(hdr) or hdr[pe_off : pe_off + 4] != b"PE\x00\x00":
            return None
        num_sec = struct.unpack_from("<H", hdr, pe_off + 6)[0]
        opt_sz = struct.unpack_from("<H", hdr, pe_off + 20)[0]
        sec_off = pe_off + 24 + opt_sz
        for i in range(num_sec):
            off = sec_off + i * 40
            if off + 40 > len(hdr):
                break
            name = hdr[off : off + 8].rstrip(b"\x00")
            if name == b".text":
                vsize, vaddr = struct.unpack_from("<II", hdr, off + 8)
                # Read in 4MB chunks to stay resilient
                buf = bytearray()
                chunk = 4 * 1024 * 1024
                for pos in range(0, vsize, chunk):
                    n = min(chunk, vsize - pos)
                    part = self.read_bytes(self.base + vaddr + pos, n)
                    if part is None:
                        return None
                    buf.extend(part)
                return vaddr, bytes(buf)
        return None
