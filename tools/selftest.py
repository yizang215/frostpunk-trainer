# -*- coding: utf-8 -*-
"""Offline self-test suite for Frostpunk Trainer v1.0.0."""
from __future__ import annotations

import ast
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src import cloud_saves
from src import frostpunk_engine as fp
from src import win32_mem as wm


def check_ast() -> None:
    files = [
        "trainer.py",
        os.path.join("src", "__init__.py"),
        os.path.join("src", "win32_mem.py"),
        os.path.join("src", "frostpunk_engine.py"),
        os.path.join("src", "cloud_saves.py"),
    ]
    for rel in files:
        path = os.path.join(ROOT, rel)
        src = open(path, encoding="utf-8").read()
        ast.parse(src, filename=rel)
    print(f"[PASS] AST syntax check ({len(files)} files)")


def check_aob_uniqueness() -> None:
    exe_path = r"D:\steam\steamapps\common\Frostpunk\Frostpunk.exe"
    if not os.path.isfile(exe_path):
        print(f"[SKIP] Game binary not found at {exe_path}")
        return
    import pefile

    data = open(exe_path, "rb").read()
    pe = pefile.PE(data=data, fast_load=True)
    text_sec = [s for s in pe.sections if s.Name.rstrip(b"\x00") == b".text"][0]
    text_rva = text_sec.VirtualAddress
    text_bytes = data[text_sec.PointerToRawData : text_sec.PointerToRawData + text_sec.SizeOfRawData]

    for name, spec in fp.GLOBAL_SIGS.items():
        hits = wm.find_pattern_in_bytes(text_bytes, spec["pattern"])
        assert len(hits) == 1, f"{name} expected 1 hit, got {len(hits)}"
        rva = wm.resolve_rip_from_bytes(
            text_bytes, text_rva, hits[0], spec["disp_off"], spec["insn_len"]
        )
        assert rva == spec["fallback_rva"], (
            f"{name} resolved 0x{rva:X} != fallback 0x{spec['fallback_rva']:X}"
        )
        print(f"[PASS] AOB unique: {name} -> base+0x{rva:X} (match @ 0x{text_rva + hits[0]:X})")


def check_cheat_mask_and_labels() -> None:
    # Ensure bit 3 (0x8 Debug events default in Frostpunk) is NOT in TRAINER_CHEAT_MASK
    assert (fp.TRAINER_CHEAT_MASK & 0x8) == 0, "Game default bit 0x8 must not be in TRAINER_CHEAT_MASK!"
    # Ensure unique bits and unique hotkeys
    bits = [c.bit for c in fp.CHEAT_DEFS]
    assert len(bits) == len(set(bits)), "Duplicate cheat bit!"
    hks = [c.hotkey for c in fp.CHEAT_DEFS if c.hotkey]
    assert len(hks) == len(set(hks)), "Duplicate hotkey!"
    # Ensure Food doesn't collide with FoodRations
    assert fp.localize_resource_name("@Resources/Names/Food")[0] == "生食材"
    assert fp.localize_resource_name("@Resources/Names/FoodRations")[0] == "食物配给"
    assert fp.localize_resource_name("@Resources/Names/Coal")[0] == "煤炭"
    assert fp.localize_resource_name("@Generated/EconomyConfig/Resources/Steam Cores/Display name")[0] == "蒸汽核心"
    print(f"[PASS] Cheat mask ({len(bits)} flags, preserves 0x8) & resource localization")


def check_cloud_backup_isolation() -> None:
    base_tmp = tempfile.mkdtemp(prefix="fp_selftest_", dir=r"D:\Temp" if os.path.isdir(r"D:\Temp") else None)
    try:
        fake_cloud_app = os.path.join(base_tmp, "323190")
        fake_remote = os.path.join(fake_cloud_app, "remote")
        os.makedirs(os.path.join(fake_remote, "saves"))
        with open(os.path.join(fake_remote, "saves", "test.save"), "wb") as f:
            f.write(b"frostpunk-test-save-payload")
        with open(os.path.join(fake_remote, "ProfileData.bin"), "wb") as f:
            f.write(b"profile-bytes")

        # 1. Backup INSIDE cloud dir must be refused
        refused = False
        try:
            cloud_saves.backup_cloud_saves(fake_remote, backup_root=os.path.join(fake_remote, "backups"))
        except ValueError:
            refused = True
        assert refused, "Backup inside remote dir must be rejected!"

        # 2. Backup OUTSIDE cloud dir must succeed and verify SHA256 on restore
        bak_root = os.path.join(base_tmp, "isolated_backups")
        dest, cnt, total = cloud_saves.backup_cloud_saves(fake_remote, backup_root=bak_root)
        assert cnt == 2 and total > 0, f"Unexpected backup count/size: {cnt}, {total}"
        assert not cloud_saves.is_inside_dir(dest, fake_cloud_app)

        # Modify file and restore from backup
        with open(os.path.join(fake_remote, "saves", "test.save"), "wb") as f:
            f.write(b"corrupted")
        restored, mismatches = cloud_saves.restore_backup(dest, fake_remote)
        assert restored == 2 and not mismatches, f"Restore check failed: {restored}, {mismatches}"
        assert open(os.path.join(fake_remote, "saves", "test.save"), "rb").read() == b"frostpunk-test-save-payload"
        print("[PASS] Cloud backup isolation & SHA256 restore verification")
    finally:
        shutil.rmtree(base_tmp, ignore_errors=True)


def check_icon() -> None:
    ico = os.path.join(ROOT, "frostpunk_trainer.ico")
    assert os.path.isfile(ico) and os.path.getsize(ico) > 100, "Icon missing or empty"
    data = open(ico, "rb").read(4)
    assert data == b"\x00\x00\x01\x00", f"Invalid ICO header: {data!r}"
    print(f"[PASS] Icon valid ({os.path.getsize(ico)} bytes)")


def main() -> int:
    check_ast()
    check_aob_uniqueness()
    check_cheat_mask_and_labels()
    check_cloud_backup_isolation()
    check_icon()
    print("\nALL SELFTESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
