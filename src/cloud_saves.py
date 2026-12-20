# -*- coding: utf-8 -*-
"""Steam Cloud save auto-detection and isolated non-cloud backup manager for Frostpunk (AppID 323190)."""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from typing import Optional

try:
    import winreg
except ImportError:
    winreg = None

APP_ID = "323190"
GAME_FOLDER_NAME = "Frostpunk"
GAME_EXE_NAME = "Frostpunk.exe"


@dataclass
class SaveFileEntry:
    rel_path: str
    full_path: str
    size: int
    mtime: float


@dataclass
class BackupEntry:
    name: str
    path: str
    file_count: int
    total_bytes: int
    created_at: str


def default_backup_root() -> str:
    local_app = os.environ.get("LOCALAPPDATA") or os.path.join(
        os.path.expanduser("~"), "AppData", "Local"
    )
    return os.path.join(local_app, "FrostpunkTrainer", "backups")


def _steam_roots_and_libs() -> tuple[list[str], list[str]]:
    roots: list[str] = []
    seen_roots: set[str] = set()

    def _add_root(path: str) -> None:
        norm = os.path.normpath(path)
        key = os.path.normcase(norm)
        if os.path.isdir(norm) and key not in seen_roots:
            seen_roots.add(key)
            roots.append(norm)

    if winreg is not None:
        for hive, subkey in (
            (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam"),
        ):
            try:
                with winreg.OpenKey(hive, subkey) as k:
                    for val_name in ("SteamPath", "InstallPath"):
                        try:
                            val, _ = winreg.QueryValueEx(k, val_name)
                            if val:
                                _add_root(val)
                        except OSError:
                            pass
            except OSError:
                pass

    for drive in ("C:", "D:", "E:", "F:", "G:"):
        for sub in (
            "Steam",
            "steam",
            r"Program Files (x86)\Steam",
            r"Program Files\Steam",
        ):
            _add_root(f"{drive}\\{sub}")

    libs: list[str] = []
    seen_libs: set[str] = set()

    def _add_lib(path: str) -> None:
        norm = os.path.normpath(path)
        key = os.path.normcase(norm)
        if os.path.isdir(norm) and key not in seen_libs:
            seen_libs.add(key)
            libs.append(norm)

    for r in roots:
        _add_lib(r)
        vdf = os.path.join(r, "steamapps", "libraryfolders.vdf")
        if os.path.isfile(vdf):
            try:
                txt = open(vdf, encoding="utf-8", errors="replace").read()
            except OSError:
                continue
            for m in re.finditer(r'"path"\s*"([^"]+)"', txt):
                _add_lib(m.group(1).replace("\\\\", "\\"))
    return roots, libs


def find_game_dir() -> Optional[str]:
    _roots, libs = _steam_roots_and_libs()
    for lib in libs:
        cand = os.path.join(lib, "steamapps", "common", GAME_FOLDER_NAME)
        if os.path.isfile(os.path.join(cand, GAME_EXE_NAME)):
            return cand
    return None


def find_cloud_save_dirs() -> list[str]:
    roots, _libs = _steam_roots_and_libs()
    found: list[str] = []
    seen: set[str] = set()
    for r in roots:
        ud = os.path.join(r, "userdata")
        if not os.path.isdir(ud):
            continue
        try:
            users = sorted(os.listdir(ud))
        except OSError:
            continue
        for uid in users:
            remote = os.path.join(ud, uid, APP_ID, "remote")
            norm = os.path.normcase(os.path.normpath(remote))
            if os.path.isdir(remote) and norm not in seen:
                seen.add(norm)
                found.append(remote)
    return found


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().upper()


def list_cloud_files(remote_dir: str) -> list[SaveFileEntry]:
    entries: list[SaveFileEntry] = []
    if not remote_dir or not os.path.isdir(remote_dir):
        return entries
    for root, _dirs, files in os.walk(remote_dir):
        for fn in files:
            full = os.path.join(root, fn)
            rel = os.path.relpath(full, remote_dir)
            try:
                st = os.stat(full)
                entries.append(SaveFileEntry(rel, full, st.st_size, st.st_mtime))
            except OSError:
                continue
    entries.sort(key=lambda e: (0 if e.rel_path.lower().endswith(".save") else 1, -e.mtime))
    return entries


def is_inside_dir(child: str, parent: str) -> bool:
    c = os.path.normcase(os.path.abspath(child))
    p = os.path.normcase(os.path.abspath(parent))
    try:
        return os.path.commonpath([c, p]) == p
    except ValueError:
        return False


def backup_cloud_saves(
    remote_dir: str,
    backup_root: Optional[str] = None,
) -> tuple[str, int, int]:
    """Copy remote_dir contents into an isolated non-cloud timestamped folder.

    Strictly refuses to write backup inside remote_dir (or its parent Steam Cloud folder).
    Returns (backup_dir, file_count, total_bytes).
    """
    if not remote_dir or not os.path.isdir(remote_dir):
        raise FileNotFoundError(f"未找到 Steam 云存档目录：{remote_dir}")

    root = backup_root or default_backup_root()
    cloud_app_dir = os.path.dirname(os.path.abspath(remote_dir))
    if is_inside_dir(root, cloud_app_dir):
        raise ValueError("安全拦截：备份目录不得位于 Steam 云同步目录内！")

    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    uid = os.path.basename(os.path.dirname(cloud_app_dir))
    dest = os.path.join(root, f"{ts}_{uid}")
    os.makedirs(dest, exist_ok=True)

    manifest = []
    total_bytes = 0
    for entry in list_cloud_files(remote_dir):
        target = os.path.join(dest, entry.rel_path)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copy2(entry.full_path, target)
        digest = sha256_file(target)
        manifest.append(
            {
                "rel_path": entry.rel_path,
                "size": entry.size,
                "sha256": digest,
            }
        )
        total_bytes += entry.size

    meta = {
        "app_id": APP_ID,
        "source_remote_dir": os.path.abspath(remote_dir),
        "created_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "files": manifest,
    }
    with open(os.path.join(dest, "_backup_manifest.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    return dest, len(manifest), total_bytes


def list_backups(backup_root: Optional[str] = None) -> list[BackupEntry]:
    root = backup_root or default_backup_root()
    if not os.path.isdir(root):
        return []
    out: list[BackupEntry] = []
    for name in sorted(os.listdir(root), reverse=True):
        path = os.path.join(root, name)
        if not os.path.isdir(path):
            continue
        mf = os.path.join(path, "_backup_manifest.json")
        created = name
        file_count = 0
        total_bytes = 0
        if os.path.isfile(mf):
            try:
                data = json.load(open(mf, encoding="utf-8"))
                created = str(data.get("created_at", name))
                files = data.get("files", [])
                file_count = len(files)
                total_bytes = sum(int(x.get("size", 0)) for x in files)
            except (OSError, ValueError):
                pass
        if file_count == 0:
            for r, _d, fs in os.walk(path):
                for fn in fs:
                    if fn == "_backup_manifest.json":
                        continue
                    file_count += 1
                    try:
                        total_bytes += os.path.getsize(os.path.join(r, fn))
                    except OSError:
                        pass
        out.append(BackupEntry(name, path, file_count, total_bytes, created))
    return out


def restore_backup(backup_dir: str, remote_dir: str) -> tuple[int, list[str]]:
    """Restore a backup directory into Steam Cloud remote_dir and verify SHA256.

    Caller MUST ensure Frostpunk.exe is NOT running before calling this function.
    """
    if not os.path.isdir(backup_dir):
        raise FileNotFoundError(f"备份目录不存在：{backup_dir}")
    if not remote_dir or not os.path.isdir(remote_dir):
        raise FileNotFoundError(f"目标云存档目录不存在：{remote_dir}")

    mf = os.path.join(backup_dir, "_backup_manifest.json")
    expected: dict[str, str] = {}
    if os.path.isfile(mf):
        try:
            data = json.load(open(mf, encoding="utf-8"))
            for item in data.get("files", []):
                expected[item["rel_path"]] = item.get("sha256", "")
        except (OSError, ValueError):
            pass

    restored = 0
    mismatches: list[str] = []
    for r, _d, files in os.walk(backup_dir):
        for fn in files:
            if fn == "_backup_manifest.json":
                continue
            src = os.path.join(r, fn)
            rel = os.path.relpath(src, backup_dir)
            dst = os.path.join(remote_dir, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            restored += 1
            if rel in expected and expected[rel]:
                if sha256_file(dst) != expected[rel]:
                    mismatches.append(rel)
    return restored, mismatches


def launch_via_steam() -> bool:
    try:
        os.startfile(f"steam://rungameid/{APP_ID}")  # type: ignore[attr-defined]
        return True
    except OSError:
        try:
            subprocess.Popen(
                ["cmd", "/c", "start", "", f"steam://rungameid/{APP_ID}"],
                creationflags=0x08000000,
            )
            return True
        except OSError:
            return False


def format_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"
