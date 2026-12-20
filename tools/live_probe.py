# -*- coding: utf-8 -*-
"""Read-only live memory probe for Frostpunk.exe (Steam AppID 323190)."""
from __future__ import annotations

import os
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
import win32_mem as wm

RVAS = {
    "gCheatSystem": 0x3FBF7A8,
    "gEconomy": 0x3FEE5B8,
    "gTechnologySystem": 0x3FBFA58,
    "gSociotechSystem": 0x3FBF720,
    "gGeneratorSystem": 0x3FEAB08,
    "gCitizenHopeSystem": 0x3FF8FE0,
    "gCitizenDiscontentSystem": 0x3FF6610,
    "gTimeSystem": 0x3FBFD58,
}


def hexdump(data: bytes, base_addr: int) -> str:
    lines = []
    for i in range(0, len(data), 16):
        chunk = data[i : i + 16]
        hx = " ".join(f"{b:02X}" for b in chunk)
        asc = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
        lines.append(f"  0x{base_addr + i:012X} (+0x{i:02X}): {hx:<47s}  {asc}")
    return "\n".join(lines)


def try_read_liquid_string(pm: wm.ProcessMemory, addr: int) -> str | None:
    """Try reading a C string pointer or inline LiquidString."""
    if addr < 0x10000 or addr > 0x7FFFFFFFFFFF:
        return None
    s = pm.read_cstr(addr, 80)
    if s and 2 <= len(s) <= 64 and all(32 <= ord(c) < 127 for c in s):
        return s
    return None


def main() -> int:
    pm = wm.ProcessMemory.open_by_name("Frostpunk.exe", read_only=True)
    if not pm:
        print("Frostpunk.exe not running or OpenProcess failed.")
        return 1
    print(f"Attached PID={pm.pid} Base=0x{pm.base:X} Size=0x{pm.size:X} Path={pm.exe_path}")
    try:
        ptrs = {}
        for name, rva in RVAS.items():
            ptr = pm.read_u64(pm.base + rva) or 0
            ptrs[name] = ptr
            print(f"  {name:26s} @ base+0x{rva:X} -> 0x{ptr:X}")

        # 1. CheatSystem
        cs = ptrs["gCheatSystem"]
        if cs:
            ec = pm.read_u32(cs + 0x68)
            init = pm.read_u8(cs + 0x6C)
            print(f"\n[CheatSystem] EnabledCheats=0x{ec or 0:08X}, InitialCheatsEnabled={init}")

        # 2. Economy::Resources (+0x2240)
        eco = ptrs["gEconomy"]
        if eco:
            raw = pm.read_bytes(eco + 0x2240, 0x40)
            print(f"\n[Economy] +0x2240..+0x2280:")
            if raw:
                print(hexdump(raw, eco + 0x2240))
                p0, p1, p2 = struct.unpack_from("<QQQ", raw, 0)
                print(f"  p0=0x{p0:X} p1=0x{p1:X} p2=0x{p2:X}")
                # Check if LiquidEngine Map<EntryPtr<Resource>, FrostpunkEconomy::Resource> or array
                for label, base_p in [("p0", p0)]:
                    if base_p > 0x10000:
                        blk = pm.read_bytes(base_p, 0x300)
                        if blk:
                            print(f"  Dump of *{label} (first 0x180 bytes):")
                            print(hexdump(blk[:0x180], base_p))
                            # Probe potential KV entry layouts (key ptr -> entry +0x60 name?)
                            for stride in (0x10, 0x18, 0x20, 0x28, 0x30, 0x38, 0x40, 0x48, 0x50):
                                hits = 0
                                samples = []
                                for idx in range(min(12, len(blk) // stride)):
                                    eo = idx * stride
                                    kp = struct.unpack_from("<Q", blk, eo)[0]
                                    if 0x100000 < kp < 0x7FFFFFFFFFFF:
                                        # check common entry name offsets
                                        for noff in (0x10, 0x18, 0x20, 0x28, 0x30, 0x60):
                                            np = pm.read_u64(kp + noff)
                                            if np and 0x100000 < np < 0x7FFFFFFFFFFF:
                                                ns = try_read_liquid_string(pm, np)
                                                if ns and any(k in ns.lower() for k in ("coal", "wood", "steel", "food", "steam", "prosth")):
                                                    hits += 1
                                                    samples.append((idx, f"+0x{noff:x}", ns, hex(kp)))
                                                    break
                                if hits >= 2:
                                    print(f"  *** MATCH stride=0x{stride:X} hits={hits}: {samples[:6]}")

        # 3. HopeSystem
        hope = ptrs["gCitizenHopeSystem"]
        if hope:
            hb = pm.read_bytes(hope + 0x2160, 0x20)
            print(f"\n[HopeSystem] +0x2160:")
            if hb:
                print(hexdump(hb, hope + 0x2160))
                h_init, h_en = hb[0], hb[1]
                tot_hope, cnt = struct.unpack_from("<fi", hb, 4)
                eff = struct.unpack_from("<f", hb, 12)[0]
                avg = (tot_hope / cnt) if cnt > 0 else 0.0
                print(f"  init={h_init} enabled={h_en} TotalHope={tot_hope:.4f} count={cnt} avg={avg:.4f} eff={eff:.4f}")

        # 4. DiscontentSystem
        dc = ptrs["gCitizenDiscontentSystem"]
        if dc:
            db = pm.read_bytes(dc + 0x2198, 0x60)
            print(f"\n[DiscontentSystem] +0x2198:")
            if db:
                d_init, d_en = db[0], db[1]
                tot_dc, cnt = struct.unpack_from("<fi", db, 0x21E8 - 0x2198)
                avg = (tot_dc / cnt) if cnt > 0 else 0.0
                mod_tot = struct.unpack_from("<f", db, 0x21C8 - 0x2198)[0]
                print(f"  init={d_init} enabled={d_en} TotalDC={tot_dc:.4f} count={cnt} avg={avg:.4f} TotalGlobalMod={mod_tot:.4f}")

        # 5. GeneratorSystem
        gen = ptrs["gGeneratorSystem"]
        if gen:
            gb = pm.read_bytes(gen + 0x2208, 0x30)
            print(f"\n[GeneratorSystem] +0x2208:")
            if gb:
                print(hexdump(gb, gen + 0x2208))
                gen_ent = struct.unpack_from("<Q", gb, 0)[0]
                print(f"  Generator ptr=0x{gen_ent:X}")
                if gen_ent > 0x10000:
                    eb = pm.read_bytes(gen_ent, 0x40)
                    if eb:
                        print("  Generator entity first 0x40:")
                        print(hexdump(eb, gen_ent))

        # 6. TechnologySystem
        tech = ptrs["gTechnologySystem"]
        if tech:
            tb = pm.read_bytes(tech + 0x2240, 0x40)
            print(f"\n[TechnologySystem] +0x2240:")
            if tb:
                print(hexdump(tb, tech + 0x2240))
                t_init = tb[0]
                t_cur = struct.unpack_from("<Q", tb, 0x20)[0]
                print(f"  init={t_init} TechBeingResearched=0x{t_cur:X}")

        # 7. SociotechSystem
        soc = ptrs["gSociotechSystem"]
        if soc:
            sb = pm.read_bytes(soc + 0xD8, 0x30)
            print(f"\n[SociotechSystem] +0xD8:")
            if sb:
                print(hexdump(sb, soc + 0xD8))
                f_last, f_cd = struct.unpack_from("<ff", sb, 0x18)
                d_last, d_cd = struct.unpack_from("<dd", sb, 0x18)
                i_last, i_cd = struct.unpack_from("<qq", sb, 0x18)
                print(f"  +0xF0/+0xF8 as f32=({f_last}, {f_cd}) f64=({d_last}, {d_cd}) i64=({i_last}, {i_cd})")

        # 8. TimeSystem
        ts = ptrs["gTimeSystem"]
        if ts:
            tb = pm.read_bytes(ts + 0xA0, 0x48)
            print(f"\n[TimeSystem] +0xA0:")
            if tb:
                t_init = tb[0]
                cur_t = struct.unpack_from("<q", tb, 0x10)[0]
                cur_t_f = struct.unpack_from("<d", tb, 0x10)[0]
                user_pause = tb[0x40]
                print(f"  init={t_init} CurrentTime(i64={cur_t}, f64={cur_t_f}) UserPause={user_pause}")
    finally:
        pm.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
