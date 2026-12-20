# -*- coding: utf-8 -*-
"""Frostpunk (Steam AppID 323190, v1.6.2 x64 Liquid Engine) external memory engine.

All operations use pure Win32 ReadProcessMemory / WriteProcessMemory with zero file
modification inside the game installation directory or Steam Cloud folder.
"""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from typing import Optional

from . import win32_mem as wm

EXE_NAME = "Frostpunk.exe"
EXPECTED_SHA256_PREFIX = "031dbfe529256b7b"

# Uniquely matched .text AOB signatures (each verified len(hits) == 1 on v1.6.2)
# with fallback RVAs for this exact build.
GLOBAL_SIGS: dict[str, dict] = {
    "gCheatSystem": {
        "pattern": "48 8B 0D ?? ?? ?? ?? 4C 8D 05 42 CE FF FF 48 83 C1 30 48 8B D3 48 83 C4",
        "disp_off": 3,
        "insn_len": 7,
        "fallback_rva": 0x3FBF7A8,
    },
    "gEconomy": {
        "pattern": "48 8B 0D ?? ?? ?? ?? E8 47 BE 41 00 84 C0 0F 84 B1 FE FF FF 84 DB 0F 84",
        "disp_off": 3,
        "insn_len": 7,
        "fallback_rva": 0x3FEE5B8,
    },
    "gCitizenHopeSystem": {
        "pattern": "48 8B 0D ?? ?? ?? ?? 83 3D ED EB 72 01 00 0F 84 B9 00 00 00 48 85 F6 0F",
        "disp_off": 3,
        "insn_len": 7,
        "fallback_rva": 0x3FF8FE0,
    },
    "gCitizenDiscontentSystem": {
        "pattern": "48 8B 05 ?? ?? ?? ?? 8B 4C 88 60 0F A3 D1 73 48 BA 03 00 00 00 48 8D 4C",
        "disp_off": 3,
        "insn_len": 7,
        "fallback_rva": 0x3FF6610,
    },
}

# Verified offsets inside FrostpunkEngine objects
OFF_CHEAT_ENABLED_FLAGS = 0x68
OFF_CHEAT_INITIAL_ENABLED = 0x6C

OFF_ECO_RESOURCES_PTR = 0x2240
OFF_ECO_RESOURCES_CNT = 0x2248
RES_ENTRY_STRIDE = 0x70
OFF_RES_KEY_PTR = 0x00
OFF_RES_AMOUNT = 0x08
OFF_RES_CAP = 0x0C
OFF_RES_VISIBLE = 0x10
OFF_RES_GATHERED = 0x30
OFF_RES_KEY_NAME_PTR = 0x28

OFF_HOPE_INITIALIZED = 0x2160
OFF_HOPE_ENABLED = 0x2161
OFF_HOPE_TOTAL = 0x2164
OFF_HOPE_COUNT = 0x2168

OFF_DC_INITIALIZED = 0x2198
OFF_DC_ENABLED = 0x2199
OFF_DC_TOTAL = 0x21E8
OFF_DC_COUNT = 0x21EC


@dataclass(frozen=True)
class CheatDef:
    bit: int
    key: str
    name: str
    desc: str
    group: str
    hotkey: str = ""
    vk: int = 0
    caution: bool = False


# Win32 VK codes for F1..F9
VK_F1 = 0x70

CHEAT_DEFS: list[CheatDef] = [
    CheatDef(
        bit=0x00000002,
        key="infinite_resources",
        name="无限资源",
        desc="建造与消耗资源时不扣除库存（部分事件判定仍建议配合资源补满）",
        group="资源与建造",
        hotkey="F1",
        vk=0x70,
    ),
    CheatDef(
        bit=0x00000004,
        key="instant_construction",
        name="瞬间建造",
        desc="所有放置的建筑与设施立即完成施工",
        group="资源与建造",
        hotkey="F2",
        vk=0x71,
    ),
    CheatDef(
        bit=0x00000100,
        key="valid_placement_everywhere",
        name="任意位置建造",
        desc="放宽地形与道路放置校验（注意勿遮挡关键枢纽）",
        group="资源与建造",
        hotkey="F9",
        vk=0x78,
    ),
    CheatDef(
        bit=0x00000200,
        key="instant_research",
        name="瞬间研发科技",
        desc="工作站选择的科技研究立即完成",
        group="科技、法典与侦察",
        hotkey="F3",
        vk=0x72,
    ),
    CheatDef(
        bit=0x00001000,
        key="reset_law_cooldown",
        name="法典无冷却",
        desc="签署法律后无需等待冷却即可继续颁布新法典",
        group="科技、法典与侦察",
        hotkey="F4",
        vk=0x73,
    ),
    CheatDef(
        bit=0x00002000,
        key="instant_expedition",
        name="侦察队瞬间抵达",
        desc="霜地侦察队与运输队移动耗时归零",
        group="科技、法典与侦察",
        hotkey="F5",
        vk=0x74,
    ),
    CheatDef(
        bit=0x00000040,
        key="immortal_citizens",
        name="市民永不死亡",
        desc="阻止市民因严寒、疾病或饥饿死亡",
        group="市民与生存",
        hotkey="F6",
        vk=0x75,
    ),
    CheatDef(
        bit=0x00000010,
        key="freeze_citizen_stats",
        name="冻结市民状态",
        desc="冻结饥饿、生病、寒冷等市民生理与情绪状态变化",
        group="市民与生存",
        hotkey="F7",
        vk=0x76,
    ),
    CheatDef(
        bit=0x00000080,
        key="no_critical_levels",
        name="无危机放逐判定",
        desc="禁用希望过低/不满过高触发的最后通牒与放逐失败判定",
        group="市民与生存",
        hotkey="F8",
        vk=0x77,
    ),
    CheatDef(
        bit=0x00004000,
        key="unlock_all_tech",
        name="解锁全部科技层级",
        desc="直接开放全部科技树层级（建议先备份云存档）",
        group="高级全解锁（慎用）",
        caution=True,
    ),
    CheatDef(
        bit=0x00008000,
        key="unlock_all_buildings",
        name="解锁全部建筑",
        desc="跳过前置条件直接解锁建造栏全部建筑",
        group="高级全解锁（慎用）",
        caution=True,
    ),
    CheatDef(
        bit=0x00010000,
        key="unlock_all_laws",
        name="解锁全部法典",
        desc="直接开放全部法典条目（可能跳过部分剧情节奏）",
        group="高级全解锁（慎用）",
        caution=True,
    ),
    CheatDef(
        bit=0x00020000,
        key="unlock_all_unlocks",
        name="解锁全部隐藏项",
        desc="开放全部场景内部解锁标记（仅建议测试或沙盒游玩）",
        group="高级全解锁（慎用）",
        caution=True,
    ),
]

TRAINER_CHEAT_MASK = 0
for _cd in CHEAT_DEFS:
    TRAINER_CHEAT_MASK |= _cd.bit

# Localized display names & display order for Frostpunk resource keys
RESOURCE_LABELS: list[tuple[str, str, int]] = [
    ("Coal", "煤炭", 0),
    ("Wood", "木材", 1),
    ("Steel", "钢材", 2),
    ("Food", "生食材", 3),
    ("FoodRations", "食物配给", 4),
    ("Steam Cores", "蒸汽核心", 5),
    ("Augmentation parts", "义肢", 6),
    ("SteelPlates", "钢板（剧本）", 7),
    ("Scaffoldings", "脚手架（剧本）", 8),
    ("Pipes", "蒸汽管道（剧本）", 9),
    ("Bodies", "尸体", 10),
]


def localize_resource_name(raw_name: str) -> tuple[str, int]:
    for token, zh, order in RESOURCE_LABELS:
        # Match exact tail or directory segment to avoid Food matching FoodRations
        if (
            raw_name.endswith("/" + token)
            or f"/{token}/" in raw_name
            or raw_name == token
        ):
            return zh, order
    short = raw_name.split("/")[-1] if raw_name else "未知资源"
    return short, 99


@dataclass
class ResourceEntry:
    index: int
    entry_addr: int
    raw_name: str
    display_name: str
    amount: int
    cap: int
    visible: bool
    gathered: int
    sort_order: int


@dataclass
class CityTelemetry:
    hope_enabled: bool = False
    hope_pct: float = 0.0
    hope_citizens: int = 0
    dc_enabled: bool = False
    dc_pct: float = 0.0
    dc_citizens: int = 0
    enabled_cheats: int = 0


def file_sha256_prefix(path: str, length: int = 16) -> str:
    if not path or not os.path.isfile(path):
        return ""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()[:length]


class FrostpunkEngine:
    def __init__(self) -> None:
        self.pm: Optional[wm.ProcessMemory] = None
        self.resolved_rvas: dict[str, int] = {}
        self.resolve_sources: dict[str, str] = {}
        self.exe_sha256: str = ""
        self.base_cheat_bits: Optional[int] = None
        self.last_error: str = ""

    @property
    def attached(self) -> bool:
        return self.pm is not None and self.pm.is_alive()

    def detach(self) -> None:
        if self.pm is not None:
            self.pm.close()
        self.pm = None
        self.resolved_rvas.clear()
        self.resolve_sources.clear()
        self.base_cheat_bits = None

    def ensure_attached(self) -> bool:
        if self.pm is not None and self.pm.is_alive():
            return True
        if self.pm is not None:
            self.detach()
        pm = wm.ProcessMemory.open_by_name(EXE_NAME, read_only=False)
        if not pm:
            # Distinguish missing process vs access denied
            pid = wm.find_pid_by_name(EXE_NAME)
            if pid:
                self.last_error = f"检测到 Frostpunk.exe (PID {pid}) 但 OpenProcess 失败，请以管理员权限运行修改器。"
            else:
                self.last_error = ""
            return False
        self.pm = pm
        self.last_error = ""
        if pm.exe_path:
            try:
                self.exe_sha256 = file_sha256_prefix(pm.exe_path, 16)
            except OSError:
                self.exe_sha256 = ""
        self._resolve_globals()
        self.base_cheat_bits = None
        return True

    def _resolve_globals(self) -> None:
        self.resolved_rvas.clear()
        self.resolve_sources.clear()
        if not self.pm:
            return
        text_info = self.pm.read_pe_text_section()
        for name, spec in GLOBAL_SIGS.items():
            resolved = None
            source = "fallback"
            if text_info is not None:
                text_rva, text_bytes = text_info
                hits = wm.find_pattern_in_bytes(text_bytes, spec["pattern"])
                if len(hits) == 1:
                    rva = wm.resolve_rip_from_bytes(
                        text_bytes,
                        text_rva,
                        hits[0],
                        spec["disp_off"],
                        spec["insn_len"],
                    )
                    if 0x2000000 <= rva < self.pm.size:
                        resolved = rva
                        source = "AOB"
            if resolved is None:
                resolved = spec["fallback_rva"]
                source = "RVA"
            self.resolved_rvas[name] = resolved
            self.resolve_sources[name] = source

    def get_system_ptr(self, name: str) -> int:
        if not self.attached or not self.pm:
            return 0
        rva = self.resolved_rvas.get(name)
        if not rva:
            return 0
        ptr = self.pm.read_u64(self.pm.base + rva) or 0
        if ptr < 0x10000 or ptr > 0x7FFFFFFFFFFF:
            return 0
        return ptr

    def is_in_game(self) -> bool:
        if not self.attached or not self.pm:
            return False
        eco = self.get_system_ptr("gEconomy")
        cs = self.get_system_ptr("gCheatSystem")
        if not eco or not cs:
            return False
        arr = self.pm.read_u64(eco + OFF_ECO_RESOURCES_PTR) or 0
        cnt = self.pm.read_u32(eco + OFF_ECO_RESOURCES_CNT) or 0
        if arr < 0x10000 or not (1 <= cnt <= 64):
            return False
        # Capture game's own non-trainer default cheat flags (e.g., 0x8 Debug events)
        if self.base_cheat_bits is None:
            cur = self.pm.read_u32(cs + OFF_CHEAT_ENABLED_FLAGS)
            if cur is not None:
                self.base_cheat_bits = cur & ~TRAINER_CHEAT_MASK
        return True

    def read_resources(self, include_hidden: bool = False) -> list[ResourceEntry]:
        if not self.is_in_game() or not self.pm:
            return []
        eco = self.get_system_ptr("gEconomy")
        arr = self.pm.read_u64(eco + OFF_ECO_RESOURCES_PTR) or 0
        cnt = self.pm.read_u32(eco + OFF_ECO_RESOURCES_CNT) or 0
        items: list[ResourceEntry] = []
        for i in range(cnt):
            e = arr + i * RES_ENTRY_STRIDE
            kp = self.pm.read_u64(e + OFF_RES_KEY_PTR) or 0
            if kp < 0x10000:
                continue
            amt = self.pm.read_i32(e + OFF_RES_AMOUNT)
            cap = self.pm.read_i32(e + OFF_RES_CAP)
            vis = bool(self.pm.read_u8(e + OFF_RES_VISIBLE) or 0)
            gath = self.pm.read_i32(e + OFF_RES_GATHERED) or 0
            if amt is None or cap is None:
                continue
            if not vis and not include_hidden:
                continue
            np = self.pm.read_u64(kp + OFF_RES_KEY_NAME_PTR) or 0
            raw_name = (self.pm.read_cstr(np, 128) if np >= 0x10000 else "") or f"Resource#{i}"
            zh_name, order = localize_resource_name(raw_name)
            items.append(
                ResourceEntry(
                    index=i,
                    entry_addr=e,
                    raw_name=raw_name,
                    display_name=zh_name,
                    amount=amt,
                    cap=cap,
                    visible=vis,
                    gathered=gath,
                    sort_order=order,
                )
            )
        items.sort(key=lambda r: (r.sort_order, r.index))
        return items

    def _get_resource_entry_addr(self, index: int) -> Optional[int]:
        if not self.is_in_game() or not self.pm:
            return None
        eco = self.get_system_ptr("gEconomy")
        arr = self.pm.read_u64(eco + OFF_ECO_RESOURCES_PTR) or 0
        cnt = self.pm.read_u32(eco + OFF_ECO_RESOURCES_CNT) or 0
        if not (0 <= index < cnt):
            return None
        return arr + index * RES_ENTRY_STRIDE

    def set_resource(self, index: int, amount: int, auto_lift_cap: bool = True) -> tuple[bool, int, int]:
        e = self._get_resource_entry_addr(index)
        if not e or not self.pm:
            return False, 0, 0
        amount = max(0, min(999999, int(amount)))
        cur_cap = self.pm.read_i32(e + OFF_RES_CAP) or 0
        if auto_lift_cap and amount > cur_cap:
            new_cap = max(amount, cur_cap)
            self.pm.write_i32(e + OFF_RES_CAP, new_cap)
        self.pm.write_i32(e + OFF_RES_AMOUNT, amount)
        rb_amt = self.pm.read_i32(e + OFF_RES_AMOUNT)
        rb_cap = self.pm.read_i32(e + OFF_RES_CAP)
        ok = rb_amt == amount
        return ok, (rb_amt or 0), (rb_cap or 0)

    def add_resource(self, index: int, delta: int, auto_lift_cap: bool = True) -> tuple[bool, int, int]:
        e = self._get_resource_entry_addr(index)
        if not e or not self.pm:
            return False, 0, 0
        cur_amt = self.pm.read_i32(e + OFF_RES_AMOUNT) or 0
        return self.set_resource(index, cur_amt + int(delta), auto_lift_cap=auto_lift_cap)

    def set_resource_cap(self, index: int, cap: int) -> tuple[bool, int]:
        e = self._get_resource_entry_addr(index)
        if not e or not self.pm:
            return False, 0
        cap = max(100, min(999999, int(cap)))
        self.pm.write_i32(e + OFF_RES_CAP, cap)
        rb = self.pm.read_i32(e + OFF_RES_CAP)
        return rb == cap, (rb or 0)

    def fill_to_cap(self, index: int) -> tuple[bool, int, int]:
        e = self._get_resource_entry_addr(index)
        if not e or not self.pm:
            return False, 0, 0
        cap = self.pm.read_i32(e + OFF_RES_CAP) or 0
        if cap <= 0:
            return False, 0, 0
        return self.set_resource(index, cap, auto_lift_cap=False)

    def fill_all_visible(self, min_cap: int = 0) -> int:
        entries = self.read_resources(include_hidden=False)
        ok_count = 0
        for r in entries:
            target = max(r.cap, min_cap) if min_cap > 0 else r.cap
            if target <= 0:
                continue
            ok, _, _ = self.set_resource(r.index, target, auto_lift_cap=(min_cap > 0))
            if ok:
                ok_count += 1
        return ok_count

    def lift_all_visible_caps(self, target_cap: int) -> int:
        entries = self.read_resources(include_hidden=False)
        ok_count = 0
        for r in entries:
            if r.cap < target_cap:
                ok, _ = self.set_resource_cap(r.index, target_cap)
                if ok:
                    ok_count += 1
        return ok_count

    def read_cheat_flags(self) -> Optional[int]:
        if not self.is_in_game() or not self.pm:
            return None
        cs = self.get_system_ptr("gCheatSystem")
        if not cs:
            return None
        return self.pm.read_u32(cs + OFF_CHEAT_ENABLED_FLAGS)

    def set_cheat_bit(self, bit: int, enabled: bool) -> tuple[bool, int]:
        if not self.is_in_game() or not self.pm:
            return False, 0
        cs = self.get_system_ptr("gCheatSystem")
        if not cs:
            return False, 0
        cur = self.pm.read_u32(cs + OFF_CHEAT_ENABLED_FLAGS)
        if cur is None:
            return False, 0
        if self.base_cheat_bits is None:
            self.base_cheat_bits = cur & ~TRAINER_CHEAT_MASK
        nxt = (cur | bit) if enabled else (cur & ~bit)
        self.pm.write_u32(cs + OFF_CHEAT_ENABLED_FLAGS, nxt)
        rb = self.pm.read_u32(cs + OFF_CHEAT_ENABLED_FLAGS) or 0
        return bool((rb & bit) == (bit if enabled else 0)), rb

    def toggle_cheat_bit(self, bit: int) -> tuple[bool, bool, int]:
        cur = self.read_cheat_flags()
        if cur is None:
            return False, False, 0
        want = not bool(cur & bit)
        ok, rb = self.set_cheat_bit(bit, want)
        return ok, want, rb

    def clear_trainer_cheats(self) -> tuple[bool, int]:
        """Clear ONLY trainer-controlled bits while preserving game's own default flags (e.g. 0x8)."""
        if not self.is_in_game() or not self.pm:
            return False, 0
        cs = self.get_system_ptr("gCheatSystem")
        if not cs:
            return False, 0
        cur = self.pm.read_u32(cs + OFF_CHEAT_ENABLED_FLAGS)
        if cur is None:
            return False, 0
        nxt = cur & ~TRAINER_CHEAT_MASK
        if self.base_cheat_bits is not None:
            nxt |= self.base_cheat_bits
        self.pm.write_u32(cs + OFF_CHEAT_ENABLED_FLAGS, nxt)
        rb = self.pm.read_u32(cs + OFF_CHEAT_ENABLED_FLAGS) or 0
        return (rb & TRAINER_CHEAT_MASK) == 0, rb

    def read_city_telemetry(self) -> CityTelemetry:
        tel = CityTelemetry()
        if not self.is_in_game() or not self.pm:
            return tel
        hope = self.get_system_ptr("gCitizenHopeSystem")
        if hope:
            h_init = bool(self.pm.read_u8(hope + OFF_HOPE_INITIALIZED) or 0)
            h_en = bool(self.pm.read_u8(hope + OFF_HOPE_ENABLED) or 0)
            h_tot = self.pm.read_f32(hope + OFF_HOPE_TOTAL) or 0.0
            h_cnt = self.pm.read_i32(hope + OFF_HOPE_COUNT) or 0
            tel.hope_enabled = h_init and h_en and h_cnt > 0
            tel.hope_citizens = h_cnt
            tel.hope_pct = max(0.0, min(100.0, (h_tot / h_cnt) * 100.0)) if h_cnt > 0 else 0.0

        dc = self.get_system_ptr("gCitizenDiscontentSystem")
        if dc:
            d_init = bool(self.pm.read_u8(dc + OFF_DC_INITIALIZED) or 0)
            d_en = bool(self.pm.read_u8(dc + OFF_DC_ENABLED) or 0)
            d_tot = self.pm.read_f32(dc + OFF_DC_TOTAL) or 0.0
            d_cnt = self.pm.read_i32(dc + OFF_DC_COUNT) or 0
            tel.dc_enabled = d_init and d_en and d_cnt > 0
            tel.dc_citizens = d_cnt
            tel.dc_pct = max(0.0, min(100.0, (d_tot / d_cnt) * 100.0)) if d_cnt > 0 else 0.0

        tel.enabled_cheats = self.read_cheat_flags() or 0
        return tel

    def diagnostics_text(self) -> str:
        lines = []
        if not self.attached or not self.pm:
            lines.append("状态：未附加到 Frostpunk.exe")
            if self.last_error:
                lines.append(f"错误：{self.last_error}")
            return "\n".join(lines)
        lines.append(f"进程：Frostpunk.exe (PID {self.pm.pid})")
        lines.append(f"基址：0x{self.pm.base:016X}  映像大小：0x{self.pm.size:X}")
        lines.append(f"路径：{self.pm.exe_path}")
        match_str = "完全匹配 v1.6.2" if self.exe_sha256 == EXPECTED_SHA256_PREFIX else "版本指纹不同（依赖 AOB 定位）"
        lines.append(f"SHA256 前缀：{self.exe_sha256 or '未知'}（{match_str}）")
        lines.append(f"当前状态：{'已进入对局/存档' if self.is_in_game() else '主菜单 / 读档中'}")
        lines.append("核心全局指针解析：")
        for name in GLOBAL_SIGS:
            rva = self.resolved_rvas.get(name, 0)
            src = self.resolve_sources.get(name, "?")
            ptr = self.get_system_ptr(name)
            lines.append(f"  {name:26s} [{src:3s}] base+0x{rva:07X} -> 0x{ptr:012X}")
        if self.is_in_game():
            flags = self.read_cheat_flags() or 0
            base_b = self.base_cheat_bits if self.base_cheat_bits is not None else 0
            lines.append(f"EnabledCheats：0x{flags:08X}（游戏默认保留位：0x{base_b:08X}）")
            res = self.read_resources(include_hidden=True)
            lines.append(f"资源槽位数：{len(res)}（可见：{sum(1 for r in res if r.visible)}）")
            for r in res:
                vis_tag = "可见" if r.visible else "隐藏"
                lines.append(f"  [{r.index:2d}] ({vis_tag}) {r.display_name} = {r.amount} / {r.cap}  [{r.raw_name}]")
            tel = self.read_city_telemetry()
            lines.append(f"希望：{tel.hope_pct:.1f}%（市民 {tel.hope_citizens}，启用={tel.hope_enabled}）")
            lines.append(f"不满：{tel.dc_pct:.1f}%（市民 {tel.dc_citizens}，启用={tel.dc_enabled}）")
        return "\n".join(lines)
