"""Offline ARM emulation checks for the SprintBoost plugin (no game process)."""
import pathlib
import struct
import sys

from keystone import Ks, KS_ARCH_ARM, KS_MODE_ARM
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_MODE_LITTLE_ENDIAN
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
    UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_C1_C0_2, UC_ARM_REG_FPEXC,
    UC_ARM_REG_S0, UC_ARM_REG_S1,
)

ROOT = pathlib.Path(__file__).resolve().parent
ELF = ROOT / "build" / "sprint_boost.elf"

PLUGIN_BASE = 0x10000000
MAIN_BASE = 0x00200000
PLAYER = 0x50000000
SP_STRUCT = 0x50010000
GC = 0x50020000
SEN = 0x50030000
ENEMY = 0x50040000
INFO = 0x50050000
STACK = 0x60000000
STACK_TOP = 0x60008000
SENTINEL = 0x6001F000
RECORD = 0x70000000
PARAMS = 0x70001000

REC_HOOKS = 0x00
REC_LOG_CALLS = 0x10
REC_HOOK_TARGET = 0x80
REC_HOOK_DETOUR = 0x84
REC_INPUT = 0x100
REC_RATE_CALLS = 0x104
REC_RATE_ACTOR = 0x108
REC_RATE_BITS = 0x10C
REC_ROOT_CALLS = 0x110
REC_ROOT_ACTOR = 0x114
REC_ROOT_BLEND0 = 0x118
REC_ROOT_BLEND1 = 0x11C
REC_RATE2_CALLS = 0x120
REC_RATE2_ACTOR = 0x124
REC_RATE2_BITS = 0x128
REC_MENU_SLIDER_VALUE = 0x130
REC_MENU_SLIDER_CALLS = 0x134
REC_MENU_SLIDER_MIN = 0x138
REC_MENU_SLIDER_MAX = 0x13C
REC_MENU_TEXT_UNF_CALLS = 0x140
REC_MENU_SPACING_CALLS = 0x144
REC_MENU_INPUT_VALUE = 0x148
REC_MENU_INPUT_CALLS = 0x14C

STUB_MAIN = PLUGIN_BASE + 0x8000
STUB_HOOK = PLUGIN_BASE + 0x8040
STUB_LOG = PLUGIN_BASE + 0x8100
STUB_INPUT = PLUGIN_BASE + 0x8140
STUB_ORIG_RATE = PLUGIN_BASE + 0x9000
STUB_ORIG_ROOT = PLUGIN_BASE + 0x9200
STUB_ORIG_RATE2 = PLUGIN_BASE + 0x9300
STUB_IG_SLIDER = PLUGIN_BASE + 0x9400
STUB_IG_TEXT_UNF = PLUGIN_BASE + 0x9440
STUB_IG_SPACING = PLUGIN_BASE + 0x9480
STUB_IG_INPUT_INT = PLUGIN_BASE + 0x94C0

ks = Ks(KS_ARCH_ARM, KS_MODE_ARM)


def asm(code: str, address: int) -> bytes:
    encoding, _ = ks.asm(code, address)
    data = bytes(encoding)
    assert data, code
    return data


def cstr(buf: bytes, off: int) -> str:
    return buf[off:buf.index(b"\0", off)].decode("latin1")


def sections(elf: bytes):
    e_shoff = struct.unpack_from("<I", elf, 0x20)[0]
    e_shentsize = struct.unpack_from("<H", elf, 0x2E)[0]
    e_shnum = struct.unpack_from("<H", elf, 0x30)[0]
    e_shstrndx = struct.unpack_from("<H", elf, 0x32)[0]
    sh = [struct.unpack_from("<10I", elf, e_shoff + i * e_shentsize) for i in range(e_shnum)]
    names = {cstr(elf, sh[e_shstrndx][4] + s[0]): s for s in sh}
    return sh, names


def symbols(elf: bytes):
    sh, names = sections(elf)
    s = names[".symtab"]
    strtab = sh[s[6]][4]
    result = {}
    for j in range(1, s[5] // 16):
        st_name, st_value, st_size, st_info, st_other, st_shndx = struct.unpack_from(
            "<IIIBBH", elf, s[4] + j * 16)
        result[cstr(elf, strtab + st_name)] = st_value
    return result


def dynamic_imports(elf: bytes):
    sh, names = sections(elf)
    ds = names[".dynsym"]
    dstr = sh[ds[6]][4]
    dynsym = []
    for j in range(ds[5] // 16):
        st_name, st_value, st_size, st_info, st_other, st_shndx = struct.unpack_from(
            "<IIIBBH", elf, ds[4] + j * 16)
        dynsym.append(cstr(elf, dstr + st_name))
    rel = names[".rel.plt"]
    out = {}
    for j in range(rel[5] // 8):
        offset, info = struct.unpack_from("<II", elf, rel[4] + j * 8)
        out[offset] = dynsym[info >> 8]
    return out


def load_segments(elf: bytes):
    hdr = struct.unpack_from("<16sHHIIIIIHHHHHH", elf)
    out = []
    for index in range(hdr[10]):
        offset = hdr[5] + index * hdr[9]
        kind, start, address, _, stored, mapped, flags, _ = struct.unpack_from("<8I", elf, offset)
        if kind == 1:
            out.append((address, start, stored, mapped, flags))
    return out


def call(mu, entry: int, a0: int = 0, a1: int = 0, a2: int = 0, a3: int = 0):
    mu.reg_write(UC_ARM_REG_SP, STACK_TOP)
    mu.reg_write(UC_ARM_REG_LR, SENTINEL)
    mu.reg_write(UC_ARM_REG_R0, a0)
    mu.reg_write(UC_ARM_REG_R1, a1)
    mu.reg_write(UC_ARM_REG_R2, a2)
    mu.reg_write(UC_ARM_REG_R3, a3)
    mu.mem_write(STACK_TOP, struct.pack("<I", 0))
    try:
        mu.emu_start(entry, SENTINEL, count=300000)
    except Exception:
        pc = mu.reg_read(UC_ARM_REG_PC)
        print(f"emulation fault: entry={entry:#x} pc={pc:#x} insn={bytes(mu.mem_read(pc, 4)).hex()}")
        raise
    return mu.reg_read(UC_ARM_REG_R0)


def main() -> int:
    elf = ELF.read_bytes()
    sym = symbols(elf)
    mu = Uc(UC_ARCH_ARM, UC_MODE_ARM | UC_MODE_LITTLE_ENDIAN)
    mu.mem_map(PLUGIN_BASE, 0x20000)
    mu.mem_map(MAIN_BASE, 0x1B00000)
    mu.mem_map(PLAYER, 0x60000)
    mu.mem_map(STACK, 0x20000)
    mu.mem_map(RECORD, 0x4000)
    mu.reg_write(UC_ARM_REG_C1_C0_2, 0x00F00000)  # enable VFP/NEON (CP10/CP11)
    mu.reg_write(UC_ARM_REG_FPEXC, 0x40000000)
    for address, start, stored, mapped, flags in load_segments(elf):
        mu.mem_write(PLUGIN_BASE + address, elf[start:start + stored])

    def lo(x): return f"#{x & 0xFFFF:#x}"
    def hi(x): return f"#{(x >> 16) & 0xFFFF:#x}"

    mu.mem_write(STUB_MAIN, asm(
        f"movw r0, {lo(MAIN_BASE)}\n"
        f"movt r0, {hi(MAIN_BASE)}\n"
        "bx lr", STUB_MAIN))

    # forge_hook_create(ForgeHook *out, target, detour, u32 *original)
    mu.mem_write(STUB_HOOK, asm(
        "push {r4, r5, r6, r7, r8, lr}\n"
        "mov r4, r0\n"
        "mov r5, r1\n"
        "mov r6, r2\n"
        "mov r7, r3\n"
        f"movw r8, {lo(RECORD)}\n"
        f"movt r8, {hi(RECORD)}\n"
        "ldr r0, [r8, #0]\n"
        "add r0, r0, #1\n"
        "str r0, [r8, #0]\n"
        "str r5, [r8, #0x80]\n"
        "str r6, [r8, #0x84]\n"
        f"movw r2, {lo(MAIN_BASE + 0x954A68)}\n"
        f"movt r2, {hi(MAIN_BASE + 0x954A68)}\n"
        "cmp r5, r2\n"
        "bne choose_rate1\n"
        f"movw r2, {lo(STUB_ORIG_ROOT)}\n"
        f"movt r2, {hi(STUB_ORIG_ROOT)}\n"
        "b choose_done\n"
        "choose_rate1:\n"
        f"movw r2, {lo(MAIN_BASE + 0x53A154)}\n"
        f"movt r2, {hi(MAIN_BASE + 0x53A154)}\n"
        "cmp r5, r2\n"
        "bne choose_rate\n"
        f"movw r2, {lo(STUB_ORIG_RATE2)}\n"
        f"movt r2, {hi(STUB_ORIG_RATE2)}\n"
        "b choose_done\n"
        "choose_rate:\n"
        f"movw r2, {lo(STUB_ORIG_RATE)}\n"
        f"movt r2, {hi(STUB_ORIG_RATE)}\n"
        "choose_done:\n"
        "str r2, [r7]\n"
        "str r5, [r4, #0]\n"
        "str r6, [r4, #4]\n"
        "str r2, [r4, #8]\n"
        "pop {r4, r5, r6, r7, r8, pc}", STUB_HOOK))

    mu.mem_write(STUB_LOG, asm(
        f"movw r2, {lo(RECORD)}\n"
        f"movt r2, {hi(RECORD)}\n"
        "ldr r3, [r2, #0x10]\n"
        "add r3, r3, #1\n"
        "str r3, [r2, #0x10]\n"
        "bx lr", STUB_LOG))

    mu.mem_write(STUB_INPUT, asm(
        f"movw r1, {lo(RECORD)}\n"
        f"movt r1, {hi(RECORD)}\n"
        "ldr r1, [r1, #0x100]\n"
        "lsr r0, r1, r0\n"
        "and r0, r0, #1\n"
        "bx lr", STUB_INPUT))

    mu.mem_write(STUB_ORIG_RATE, asm(
        "push {r4, lr}\n"
        "mov r4, r0\n"
        f"movw r2, {lo(RECORD)}\n"
        f"movt r2, {hi(RECORD)}\n"
        "ldr r3, [r2, #0x104]\n"
        "add r3, r3, #1\n"
        "str r3, [r2, #0x104]\n"
        "str r4, [r2, #0x108]\n"
        "vmov r1, s0\n"
        "str r1, [r2, #0x10c]\n"
        # Stand-in for the game's SetMotionRate writing the clip timing bounds.
        "movw r3, #0\n"
        "movt r3, #0x3f80\n"
        "str r3, [r4, #0x4f0]\n"
        "str r3, [r4, #0x4f4]\n"
        "pop {r4, lr}\n"
        "bx lr", STUB_ORIG_RATE))

    mu.mem_write(STUB_ORIG_RATE2, asm(
        "push {r4, lr}\n"
        "mov r4, r0\n"
        f"movw r2, {lo(RECORD)}\n"
        f"movt r2, {hi(RECORD)}\n"
        "ldr r3, [r2, #0x120]\n"
        "add r3, r3, #1\n"
        "str r3, [r2, #0x120]\n"
        "str r4, [r2, #0x124]\n"
        "vmov r1, s0\n"
        "str r1, [r2, #0x128]\n"
        # Stand-in for the game's second setter: store the rate at slot 1 +0x58.
        "movw r3, #0x64c\n"
        "add r3, r4, r3\n"
        "str r1, [r3]\n"
        "pop {r4, lr}\n"
        "bx lr", STUB_ORIG_RATE2))

    mu.mem_write(STUB_ORIG_ROOT, asm(
        "push {r4, lr}\n"
        "mov r4, r0\n"
        f"movw r3, {lo(RECORD)}\n"
        f"movt r3, {hi(RECORD)}\n"
        "ldr r1, [r3, #0x110]\n"
        "add r1, r1, #1\n"
        "str r1, [r3, #0x110]\n"
        "str r4, [r3, #0x114]\n"
        # Stand-in for root integration: add (1.0, 1.0) to position X and Z.
        "vldr s0, [r4, #0x40]\n"
        "vmov.f32 s2, #1.000000e+00\n"
        "vadd.f32 s0, s0, s2\n"
        "vstr s0, [r4, #0x40]\n"
        "vldr s0, [r4, #0x48]\n"
        "vadd.f32 s0, s0, s2\n"
        "vstr s0, [r4, #0x48]\n"
        "pop {r4, lr}\n"
        "bx lr", STUB_ORIG_ROOT))

    # Forge Plugin UI stubs: igSliderInt writes the scripted percent into *v.
    mu.mem_write(STUB_IG_SLIDER, asm(
        "push {r4, r5, lr}\n"
        "mov r4, r1\n"
        f"movw r5, {lo(RECORD)}\n"
        f"movt r5, {hi(RECORD)}\n"
        "ldr r0, [r5, #0x134]\n"
        "add r0, r0, #1\n"
        "str r0, [r5, #0x134]\n"
        "str r2, [r5, #0x138]\n"
        "str r3, [r5, #0x13C]\n"
        "ldr r0, [r5, #0x130]\n"
        "str r0, [r4]\n"
        "mov r0, #1\n"
        "pop {r4, r5, pc}\n", STUB_IG_SLIDER))
    mu.mem_write(STUB_IG_TEXT_UNF, asm(
        f"movw r0, {lo(RECORD)}\n"
        f"movt r0, {hi(RECORD)}\n"
        "ldr r1, [r0, #0x140]\n"
        "add r1, r1, #1\n"
        "str r1, [r0, #0x140]\n"
        "bx lr", STUB_IG_TEXT_UNF))
    mu.mem_write(STUB_IG_SPACING, asm(
        f"movw r0, {lo(RECORD)}\n"
        f"movt r0, {hi(RECORD)}\n"
        "ldr r1, [r0, #0x144]\n"
        "add r1, r1, #1\n"
        "str r1, [r0, #0x144]\n"
        "bx lr", STUB_IG_SPACING))
    # igInputInt writes only when REC_MENU_INPUT_VALUE is non-zero, so slider
    # tests (which leave it zero) are not overwritten by the input field.
    mu.mem_write(STUB_IG_INPUT_INT, asm(
        "push {r4, r5, lr}\n"
        "mov r4, r1\n"
        f"movw r5, {lo(RECORD)}\n"
        f"movt r5, {hi(RECORD)}\n"
        "ldr r0, [r5, #0x14C]\n"
        "add r0, r0, #1\n"
        "str r0, [r5, #0x14C]\n"
        "ldr r0, [r5, #0x148]\n"
        "cmp r0, #0\n"
        "beq ig_input_no_write\n"
        "str r0, [r4]\n"
        "ig_input_no_write:\n"
        "mov r0, #0\n"
        "pop {r4, r5, pc}\n", STUB_IG_INPUT_INT))

    stubs = {
        "forge_mem_getMainTextAddr": STUB_MAIN,
        "forge_hook_create": STUB_HOOK,
        "forge_log": STUB_LOG,
        "forge_input_isDown": STUB_INPUT,
        "igSliderInt": STUB_IG_SLIDER,
        "igTextUnformatted": STUB_IG_TEXT_UNF,
        "igSpacing": STUB_IG_SPACING,
        "igInputInt": STUB_IG_INPUT_INT,
    }
    for offset, name in dynamic_imports(elf).items():
        mu.mem_write(PLUGIN_BASE + offset, struct.pack("<I", stubs[name]))

    def r32(addr): return struct.unpack("<I", mu.mem_read(addr, 4))[0]
    def r16(addr): return struct.unpack("<H", mu.mem_read(addr, 2))[0]
    def w32(addr, val): mu.mem_write(addr, struct.pack("<I", val))
    def w16(addr, val): mu.mem_write(addr, struct.pack("<H", val))
    def w8(addr, val): mu.mem_write(addr, bytes([val]))
    def wf(addr, val): mu.mem_write(addr, struct.pack("<f", val))
    def fb(addr): return struct.unpack("<f", mu.mem_read(addr, 4))[0]

    checks = []

    def check(name, ok, detail=""):
        checks.append(bool(ok))
        print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""))

    # Global pointers.
    # Runtime global addresses, already including the 0x200000 main base.
    w32(0x1A85B58, SP_STRUCT)
    w32(0x1A8CA48, GC)
    w32(0x1A51FE0, SEN)
    w32(GC + 0x30, 0)
    w32(SP_STRUCT + 0x1c, PLAYER)

    # Player and enemy defaults.
    w8(PLAYER + 0x1054, 1)
    w8(PLAYER + 0x114C, 0)
    w32(PLAYER + 0x13CC, 1)    # local hunter, reads this console's pad
    w32(PLAYER + 0x13C8, 0)
    wf(PLAYER + 0x13E0, 100.0)
    wf(PLAYER + 0x13E4, 100.0)
    w16(PLAYER + 0x2506, 2)
    w16(PLAYER + 0x250A, 2)
    w32(SEN + 0x1c, 0)
    w8(ENEMY + 0x1054, 1)
    w32(ENEMY + 0x1428, INFO)
    w16(INFO + 0x1B6, 1)       # large monster
    w32(INFO + 0x370, 5000)    # alive
    w32(INFO + 0x254, 0)       # aggro for slot 0
    w32(INFO + 0x29C, 0)       # notice meter for slot 0

    # onLoad / onInit.
    mu.mem_write(PARAMS, bytes(128))
    call(mu, PLUGIN_BASE + sym["forge_onLoad"], PARAMS)
    check("plugin version 2.0.0", struct.unpack_from("<HHH", mu.mem_read(PARAMS, 6)) == (2, 0, 0))
    call(mu, PLUGIN_BASE + sym["forge_onInit"])
    check("no hook at startup", r32(RECORD + REC_HOOKS) == 0)
    w32(RECORD + REC_INPUT, 0)
    w32(PLAYER + 0x13CC, 0)   # irrelevant to installation now
    w32(PLAYER + 0x13C8, 2)   # menu/other: must not install
    call(mu, PLUGIN_BASE + sym["forge_onUpdate"], 0)
    check("no hook outside quest/village mode", r32(RECORD + REC_HOOKS) == 0)
    w32(PLAYER + 0x13C8, 0)
    call(mu, PLUGIN_BASE + sym["forge_onUpdate"], 0)
    check("both rate hooks + motion hook installed once quest hunter exists",
          r32(RECORD + REC_HOOKS) == 3,
          str(r32(RECORD + REC_HOOKS)))
    check("rate hook targets SetMotionRate main+0x53A0F8",
          r32(PLUGIN_BASE + sym["g_rate_hook"]) == MAIN_BASE + 0x53A0F8)
    check("rate hook detour installed",
          r32(PLUGIN_BASE + sym["g_rate_hook"] + 4) == PLUGIN_BASE + sym["motion_rate_detour"])
    check("rate2 hook targets second motion-slot setter main+0x53A154",
          r32(PLUGIN_BASE + sym["g_rate2_hook"]) == MAIN_BASE + 0x53A154)
    check("rate2 hook detour installed",
          r32(PLUGIN_BASE + sym["g_rate2_hook"] + 4) == PLUGIN_BASE + sym["motion_rate2_detour"])
    check("rate2 hook original captured",
          r32(PLUGIN_BASE + sym["g_rate2_hook"] + 8) == STUB_ORIG_RATE2,
          hex(r32(PLUGIN_BASE + sym["g_rate2_hook"] + 8)))
    check("motion hook targets per-frame motion update main+0x954A68",
          r32(PLUGIN_BASE + sym["g_motion_hook"]) == MAIN_BASE + 0x954A68)
    check("motion hook detour installed",
          r32(PLUGIN_BASE + sym["g_motion_hook"] + 4) == PLUGIN_BASE + sym["motion_update_detour"])
    check("motion hook original captured",
          r32(PLUGIN_BASE + sym["g_motion_hook"] + 8) == STUB_ORIG_ROOT,
          hex(r32(PLUGIN_BASE + sym["g_motion_hook"] + 8)))

    def set_input(held):
        w32(RECORD + REC_INPUT, held)

    def update():
        call(mu, PLUGIN_BASE + sym["forge_onUpdate"], 0)

    def rate(actor, f):
        before = r32(RECORD + REC_RATE_CALLS)
        mu.reg_write(UC_ARM_REG_S0, struct.unpack("<I", struct.pack("<f", f))[0])
        call(mu, PLUGIN_BASE + sym["motion_rate_detour"], actor, 0)
        return r32(RECORD + REC_RATE_CALLS) > before, fb(RECORD + REC_RATE_BITS)

    def rate2(actor, f):
        before = r32(RECORD + REC_RATE2_CALLS)
        mu.reg_write(UC_ARM_REG_S0, struct.unpack("<I", struct.pack("<f", f))[0])
        call(mu, PLUGIN_BASE + sym["motion_rate2_detour"], actor, 0)
        return r32(RECORD + REC_RATE2_CALLS) > before, fb(RECORD + REC_RATE2_BITS)

    def root(actor):
        before = r32(RECORD + REC_ROOT_CALLS)
        wf(actor + 0x40, 0.0)
        wf(actor + 0x48, 0.0)
        call(mu, PLUGIN_BASE + sym["motion_update_detour"], actor, 0)
        return r32(RECORD + REC_ROOT_CALLS) > before, fb(actor + 0x40), fb(actor + 0x48)

    R = 1 << 7
    B = 1 << 1
    set_input(0)
    update()
    ok, got = rate(PLAYER, 1.25)
    check("R released: normal sprint rate 1.25", ok and abs(got - 1.25) < 1e-6, str(got))

    # R pressed while the sprint is already playing: onUpdate must re-apply the
    # game's stored base rate, without requiring another game SetMotionRate call.
    set_input(R)
    before = r32(RECORD + REC_RATE_CALLS)
    update()
    check("R held + sheathed + undetected + sprint: game rate re-applied x1.2",
          r32(RECORD + REC_RATE_CALLS) == before + 1 and abs(fb(RECORD + REC_RATE_BITS) - 1.5) < 1e-6,
          str(fb(RECORD + REC_RATE_BITS)))
    ok, mx, mz = root(PLAYER)
    expected_move = 2.0 / 1.2
    check("per-frame root displacement scaled by 2/1.2 (animation stays 1.2x)",
          ok and abs(mx - expected_move) < 1e-5 and abs(mz - expected_move) < 1e-5,
          f"{mx:.5f}, {mz:.5f}")

    ok, got = rate(PLAYER, 1.25)
    check("subsequent game SetMotionRate call is x1.2", ok and abs(got - 1.5) < 1e-6, str(got))
    ok, got = rate2(PLAYER, 1.25)
    check("second motion slot (slope layer) rate is x1.2", ok and abs(got - 1.5) < 1e-6, str(got))

    # Uphill: the game lowers the incoming base rate (~1.1).  The plugin pins
    # the sprint animation target to the flat sprint base (1.25 x 1.2 = 1.5)
    # so uphill animates at the same speed as flat ground, while ground-delta
    # compensation uses the incoming rate to keep total travel at 2x.
    ok, got = rate(PLAYER, 1.1)
    expected_uphill_anim = 1.25 * 1.2
    check("uphill rate 1.1 uses the flat animation target (1.25 x 1.2 = 1.5)",
          ok and abs(got - expected_uphill_anim) < 1e-5, str(got))
    ok, got = rate2(PLAYER, 1.1)
    check("uphill second motion slot also uses the flat animation target (1.5)",
          ok and abs(got - expected_uphill_anim) < 1e-5, str(got))
    ok, mx, mz = root(PLAYER)
    expected_uphill_delta = 2.0 * 1.1 / (1.25 * 1.2)
    check("uphill ground delta compensated to keep total speed 2x",
          ok and abs(mx - expected_uphill_delta) < 1e-5 and abs(mz - expected_uphill_delta) < 1e-5,
          f"{mx:.5f}, {mz:.5f}")
    ok, got = rate(PLAYER, 1.25)
    check("flat rate 1.25 animation target is 1.5 (x1.2)",
          ok and abs(got - 1.5) < 1e-5, str(got))
    ok, got = rate2(PLAYER, 1.25)
    check("flat second slot is x1.2", ok and abs(got - 1.5) < 1e-5, str(got))
    # Downhill: the game raises the incoming rate (~1.4).  The animation target
    # stays at the flat value instead of following the higher rate.
    ok, got = rate(PLAYER, 1.4)
    check("downhill rate 1.4 keeps the flat animation target (1.5)",
          ok and abs(got - 1.5) < 1e-5, str(got))
    ok, got = rate2(PLAYER, 1.4)
    check("downhill second motion slot keeps the flat animation target (1.5)",
          ok and abs(got - 1.5) < 1e-5, str(got))
    ok, mx, mz = root(PLAYER)
    expected_downhill_delta = 2.0 * 1.4 / (1.25 * 1.2)
    check("downhill ground delta compensated to keep total speed 2x",
          ok and abs(mx - expected_downhill_delta) < 1e-5 and abs(mz - expected_downhill_delta) < 1e-5,
          f"{mx:.5f}, {mz:.5f}")
    rate(PLAYER, 1.25)   # restore normal flat-rate delta factor

    # Dune-crest chain seen in the device log: spill preserves momentum through
    # airborne 0004:0000 -> landing 0002:0017 / 0002:0016 -> sprint 0002:0002.
    w16(PLAYER + 0x2506, 4)
    w16(PLAYER + 0x250A, 0)
    wf(PLAYER + 0x40, 0.0)
    wf(PLAYER + 0x48, 0.0)
    update()   # starts air-frame position tracking
    ok, got = rate(PLAYER, 1.0)
    check("airborne 0004:0000 keeps momentum: animation x1.2", ok and abs(got - 1.2) < 1e-6, str(got))
    ok, got = rate2(PLAYER, 1.0)
    check("airborne 0004:0000 second motion slot is also x1.2",
          ok and abs(got - 1.2) < 1e-6, str(got))
    ok, mx, mz = root(PLAYER)
    check("airborne 0004:0000 root-motion hook leaves air movement to velocity path",
          ok and abs(mx - 1.0) < 1e-6 and abs(mz - 1.0) < 1e-6,
          f"{mx:.5f}, {mz:.5f}")
    update()   # onUpdate sees the 1.0 unit displacement above and scales it
    check("airborne forward displacement kept at the confirmed x1.6667",
          abs(fb(PLAYER + 0x40) - (5.0 / 3.0)) < 1e-5 and
          abs(fb(PLAYER + 0x48) - (5.0 / 3.0)) < 1e-5,
          f"{fb(PLAYER + 0x40):.5f}, {fb(PLAYER + 0x48):.5f}")
    for act_no in (0x17, 0x16, 0x15, 0x02):
        w16(PLAYER + 0x2506, 2)
        w16(PLAYER + 0x250A, act_no)
        update()
        ok, got = rate(PLAYER, 1.25)
        check(f"landing/return action 0002:{act_no:04x} keeps momentum: animation x1.2",
              ok and abs(got - 1.5) < 1e-6, str(got))
        ok, got = rate2(PLAYER, 1.0)
        check(f"landing/return action 0002:{act_no:04x} second slot keeps x1.2",
              ok and abs(got - 1.2) < 1e-6, str(got))

    # Stairs step-downs observed in device logs: 0001:0004 (07:54) and
    # 0002:000c (08:02).  They are different from the 0004:0000 air state,
    # but belong to the same sprint momentum chain.
    for group, act_no in ((1, 0x04), (2, 0x0C)):
        # Reset step-down position tracking by returning to the sprint state.
        w16(PLAYER + 0x2506, 2)
        w16(PLAYER + 0x250A, 2)
        update()
        w16(PLAYER + 0x2506, group)
        w16(PLAYER + 0x250A, act_no)
        wf(PLAYER + 0x40, 0.0)
        wf(PLAYER + 0x48, 0.0)
        update()
        ok, got = rate(PLAYER, 1.25)
        check(f"step-down {group:04x}:{act_no:04x} keeps momentum: animation x1.2",
              ok and abs(got - 1.5) < 1e-6, str(got))
        ok, got = rate2(PLAYER, 1.0)
        check(f"step-down {group:04x}:{act_no:04x} second slot keeps x1.2",
              ok and abs(got - 1.2) < 1e-6, str(got))
        wf(PLAYER + 0x40, 1.0)
        wf(PLAYER + 0x48, 1.0)
        update()
        check(f"step-down {group:04x}:{act_no:04x} displacement gets 2x ground boost",
              abs(fb(PLAYER + 0x40) - 2.0) < 1e-5 and abs(fb(PLAYER + 0x48) - 2.0) < 1e-5,
              f"{fb(PLAYER + 0x40):.5f}, {fb(PLAYER + 0x48):.5f}")

    # Return to the normal sprint state before checking stamina restoration.
    w16(PLAYER + 0x2506, 2)
    w16(PLAYER + 0x250A, 0x02)
    update()

    # Infinite stamina: any drop while boosted is restored to the baseline.
    wf(PLAYER + 0x13E0, 80.0)
    update()
    check("stamina loss during boosted sprint restored", abs(fb(PLAYER + 0x13E0) - 100.0) < 1e-6,
          str(fb(PLAYER + 0x13E0)))

    # Releasing R ends speed and stamina restoration.
    set_input(0)
    before = r32(RECORD + REC_RATE_CALLS)
    before2 = r32(RECORD + REC_RATE2_CALLS)
    update()
    check("R released: stored rate reverted immediately",
          r32(RECORD + REC_RATE_CALLS) == before + 1 and abs(fb(RECORD + REC_RATE_BITS) - 1.25) < 1e-6,
          str(fb(RECORD + REC_RATE_BITS)))
    check("R released: second motion slot rate reverted immediately",
          r32(RECORD + REC_RATE2_CALLS) == before2 + 1 and abs(fb(RECORD + REC_RATE2_BITS) - 1.0) < 1e-6,
          str(fb(RECORD + REC_RATE2_BITS)))
    ok, mx, mz = root(PLAYER)
    check("R released: root displacement unmodified",
          ok and abs(mx - 1.0) < 1e-6 and abs(mz - 1.0) < 1e-6,
          f"{mx:.5f}, {mz:.5f}")
    wf(PLAYER + 0x13E0, 95.0)
    update()
    check("R released: stamina drains normally", abs(fb(PLAYER + 0x13E0) - 95.0) < 1e-6,
          str(fb(PLAYER + 0x13E0)))

    # Stick only / walking: different action, never boosted.
    wf(PLAYER + 0x13E0, 100.0)
    w16(PLAYER + 0x2506, 2)
    w16(PLAYER + 0x250A, 1)
    set_input(0)
    update()
    ok, got = rate(PLAYER, 1.0)
    check("stick only (walk 0002:0001): no boost", ok and abs(got - 1.0) < 1.6e-6, str(got))
    w16(PLAYER + 0x250A, 2)
    set_input(0)
    update()
    rate(PLAYER, 1.25)  # re-establish a base rate for the sprint action

    # Weapon drawn / hub / non-sprint actions.
    for label, mutate, restore in [
        ("weapon drawn", lambda: w8(PLAYER + 0x114C, 1), lambda: w8(PLAYER + 0x114C, 0)),
        ("outside quest/village (mode 2)", lambda: w32(PLAYER + 0x13C8, 2), lambda: w32(PLAYER + 0x13C8, 0)),
    ]:
        mutate()
        set_input(R)
        update()
        ok, got = rate(PLAYER, 1.25)
        check(label + ": no boost", ok and abs(got - 1.25) < 1e-6, str(got))
        set_input(0)
        update()
        restore()
        update()
        rate(PLAYER, 1.25)

    # Village sprint uses 0002:03ea (seen in the 08:19 device log), not the
    # quest's 0002:0002.  Movement x1.5, animation stays x1.2.
    w32(PLAYER + 0x13C8, 1)
    w16(PLAYER + 0x2506, 2)
    w16(PLAYER + 0x250A, 0x03EA)
    set_input(R)
    update()
    ok, got = rate(PLAYER, 1.25)
    check("village sprint 0002:03ea keeps animation x1.2", ok and abs(got - 1.5) < 1e-6, str(got))
    ok, got = rate2(PLAYER, 1.0)
    check("village sprint 0002:03ea second slot keeps x1.2", ok and abs(got - 1.2) < 1e-6, str(got))
    ok, mx, mz = root(PLAYER)
    expected_village_move = 1.5 / 1.2
    check("village sprint 0002:03ea root displacement gets 1.5x ground boost",
          ok and abs(mx - expected_village_move) < 1e-5 and abs(mz - expected_village_move) < 1e-5,
          f"{mx:.5f}, {mz:.5f}")
    wf(PLAYER + 0x13E0, 80.0)
    update()
    check("village sprint 0002:03ea stamina restored", abs(fb(PLAYER + 0x13E0) - 100.0) < 1e-6,
          str(fb(PLAYER + 0x13E0)))
    w32(PLAYER + 0x13C8, 0)
    set_input(0)
    update()
    rate(PLAYER, 1.25)

    # Monster conditions: only living large monsters in the hunter's area that
    # notice/aggro this hunter block the effect.
    w32(SEN + 0x1c, ENEMY)
    base_cases = [
        ("large monster, same area, notice > 0", lambda: w32(INFO + 0x29C, 17), "block"),
        ("large monster, same area, notice reset + aggro > 0", lambda: (w32(INFO + 0x29C, 0), w32(INFO + 0x254, 1)), "block"),
        ("same, aggro cleared", lambda: w32(INFO + 0x254, 0), "allow"),
        ("monster in another area", lambda: w8(ENEMY + 0x1054, 2), "allow"),
        ("monster back, dead", lambda: (w8(ENEMY + 0x1054, 1), w32(INFO + 0x370, 0)), "allow"),
        ("revived, but small monster (net id >= 10000)", lambda: (w32(INFO + 0x370, 5000), w16(INFO + 0x1B6, 10000)), "allow"),
    ]
    for label, mutate, expect in base_cases:
        mutate()
        set_input(R)
        update()
        ok, got = rate(PLAYER, 1.25)
        boosted = abs(got - 1.5) < 1e-6
        check(label, ok and boosted == (expect == "allow"), str(got))
        set_input(0)
        update()
        rate(PLAYER, 1.25)

    # Back to a totally safe baseline, verify notice + aggro at threshold blocks.
    w8(ENEMY + 0x1054, 1)
    w16(INFO + 0x1B6, 1)
    w32(INFO + 0x370, 5000)
    w32(INFO + 0x29C, 0)
    w32(INFO + 0x254, 0)
    set_input(R)
    update()
    ok, got = rate(PLAYER, 1.25)
    check("safe again after monster cleared", ok and abs(got - 1.5) < 1e-6, str(got))

    # Forge menu "Plugin UI": the slider sets the main movement speed (percent).
    w32(RECORD + REC_MENU_SLIDER_VALUE, 200)
    w32(RECORD + REC_MENU_INPUT_VALUE, 0)
    before_slider = r32(RECORD + REC_MENU_SLIDER_CALLS)
    before_input = r32(RECORD + REC_MENU_INPUT_CALLS)
    call(mu, PLUGIN_BASE + sym["forge_onImGuiRender"])
    check("Forge menu draws the movement slider (100..500) and custom input",
          r32(RECORD + REC_MENU_SLIDER_CALLS) == before_slider + 1 and
          r32(RECORD + REC_MENU_SLIDER_MIN) == 100 and
          r32(RECORD + REC_MENU_SLIDER_MAX) == 500 and
          r32(RECORD + REC_MENU_INPUT_CALLS) == before_input + 1,
          f"calls={r32(RECORD + REC_MENU_SLIDER_CALLS)} "
          f"min={r32(RECORD + REC_MENU_SLIDER_MIN)} max={r32(RECORD + REC_MENU_SLIDER_MAX)} "
          f"input_calls={r32(RECORD + REC_MENU_INPUT_CALLS)}")
    check("Forge menu default is move 2.0 with the existing derived speeds",
          abs(fb(PLUGIN_BASE + sym["g_move_multiplier"]) - 2.0) < 1e-6 and
          abs(fb(PLUGIN_BASE + sym["g_anim_multiplier"]) - 1.2) < 1e-6 and
          abs(fb(PLUGIN_BASE + sym["g_village_target"]) - 1.5) < 1e-6 and
          abs(fb(PLUGIN_BASE + sym["g_air_multiplier"]) - (5.0 / 3.0)) < 1e-5,
          f"move={fb(PLUGIN_BASE + sym['g_move_multiplier'])} "
          f"anim={fb(PLUGIN_BASE + sym['g_anim_multiplier'])} "
          f"village={fb(PLUGIN_BASE + sym['g_village_target'])} "
          f"air={fb(PLUGIN_BASE + sym['g_air_multiplier'])}")
    check("Forge menu static labels and spacing are drawn",
          r32(RECORD + REC_MENU_TEXT_UNF_CALLS) >= 1 and
          r32(RECORD + REC_MENU_SPACING_CALLS) >= 1)

    # Slider upper bound: 500% (5.0x).
    w32(RECORD + REC_MENU_SLIDER_VALUE, 500)
    call(mu, PLUGIN_BASE + sym["forge_onImGuiRender"])
    check("Forge menu slider 500% derives move 5.0 / animation 1.8 / village 3.0 / air 11/3",
          r32(PLUGIN_BASE + sym["g_move_percent"]) == 500 and
          r32(PLUGIN_BASE + sym["g_move_slider_percent"]) == 500 and
          abs(fb(PLUGIN_BASE + sym["g_move_multiplier"]) - 5.0) < 1e-6 and
          abs(fb(PLUGIN_BASE + sym["g_anim_multiplier"]) - 1.8) < 1e-6 and
          abs(fb(PLUGIN_BASE + sym["g_village_target"]) - 3.0) < 1e-6 and
          abs(fb(PLUGIN_BASE + sym["g_air_multiplier"]) - (11.0 / 3.0)) < 1e-5,
          f"move={fb(PLUGIN_BASE + sym['g_move_multiplier'])} "
          f"anim={fb(PLUGIN_BASE + sym['g_anim_multiplier'])} "
          f"village={fb(PLUGIN_BASE + sym['g_village_target'])} "
          f"air={fb(PLUGIN_BASE + sym['g_air_multiplier'])}")

    # Custom input can go beyond the slider maximum: 800% = 8.0x.
    w32(RECORD + REC_MENU_INPUT_VALUE, 800)
    call(mu, PLUGIN_BASE + sym["forge_onImGuiRender"])
    check("Forge menu input accepts 800% beyond the 500% slider",
          r32(PLUGIN_BASE + sym["g_move_percent"]) == 800 and
          abs(fb(PLUGIN_BASE + sym["g_move_multiplier"]) - 8.0) < 1e-6 and
          abs(fb(PLUGIN_BASE + sym["g_anim_multiplier"]) - 2.4) < 1e-6 and
          abs(fb(PLUGIN_BASE + sym["g_village_target"]) - 4.5) < 1e-6 and
          abs(fb(PLUGIN_BASE + sym["g_air_multiplier"]) - (17.0 / 3.0)) < 1e-5,
          f"percent={r32(PLUGIN_BASE + sym['g_move_percent'])} "
          f"anim={fb(PLUGIN_BASE + sym['g_anim_multiplier'])} "
          f"village={fb(PLUGIN_BASE + sym['g_village_target'])} "
          f"air={fb(PLUGIN_BASE + sym['g_air_multiplier'])}")
    w32(RECORD + REC_MENU_INPUT_VALUE, 0)
    call(mu, PLUGIN_BASE + sym["forge_onImGuiRender"])
    check("custom 800% stays authoritative while the slider thumb stays at 500",
          r32(PLUGIN_BASE + sym["g_move_percent"]) == 800 and
          r32(PLUGIN_BASE + sym["g_move_slider_percent"]) == 500 and
          abs(fb(PLUGIN_BASE + sym["g_move_multiplier"]) - 8.0) < 1e-6)

    # Custom input is clamped to 100%..1000%.
    w32(RECORD + REC_MENU_INPUT_VALUE, 2000)
    call(mu, PLUGIN_BASE + sym["forge_onImGuiRender"])
    check("custom input above 1000% clamps to 1000%",
          r32(PLUGIN_BASE + sym["g_move_percent"]) == 1000 and
          abs(fb(PLUGIN_BASE + sym["g_move_multiplier"]) - 10.0) < 1e-6 and
          abs(fb(PLUGIN_BASE + sym["g_anim_multiplier"]) - 2.8) < 1e-6,
          f"percent={r32(PLUGIN_BASE + sym['g_move_percent'])} "
          f"anim={fb(PLUGIN_BASE + sym['g_anim_multiplier'])}")
    w32(RECORD + REC_MENU_INPUT_VALUE, 50)
    call(mu, PLUGIN_BASE + sym["forge_onImGuiRender"])
    check("custom input below 100% clamps to 100% (vanilla)",
          r32(PLUGIN_BASE + sym["g_move_percent"]) == 100 and
          abs(fb(PLUGIN_BASE + sym["g_move_multiplier"]) - 1.0) < 1e-6 and
          abs(fb(PLUGIN_BASE + sym["g_anim_multiplier"]) - 1.0) < 1e-6)
    w32(RECORD + REC_MENU_INPUT_VALUE, 0)

    # 100% = vanilla for every derived sprint-chain speed.
    w32(RECORD + REC_MENU_SLIDER_VALUE, 100)
    call(mu, PLUGIN_BASE + sym["forge_onImGuiRender"])
    check("Forge menu 100% gives vanilla move/animation/village/air",
          r32(PLUGIN_BASE + sym["g_move_percent"]) == 100 and
          abs(fb(PLUGIN_BASE + sym["g_move_multiplier"]) - 1.0) < 1e-6 and
          abs(fb(PLUGIN_BASE + sym["g_anim_multiplier"]) - 1.0) < 1e-6 and
          abs(fb(PLUGIN_BASE + sym["g_village_target"]) - 1.0) < 1e-6 and
          abs(fb(PLUGIN_BASE + sym["g_air_multiplier"]) - 1.0) < 1e-6,
          f"move={fb(PLUGIN_BASE + sym['g_move_multiplier'])} "
          f"anim={fb(PLUGIN_BASE + sym['g_anim_multiplier'])}")
    update()
    rate(PLAYER, 1.25)
    ok, got = rate(PLAYER, 1.25)
    check("menu 100%: task sprint animation target is vanilla 1.25",
          ok and abs(got - 1.25) < 1e-5, str(got))
    ok, mx, mz = root(PLAYER)
    check("menu 100%: task sprint root displacement is not boosted (1.0x)",
          ok and abs(mx - 1.0) < 1e-5 and abs(mz - 1.0) < 1e-5,
          f"{mx:.5f}, {mz:.5f}")

    # 250% = move 2.5, animation 1.3, village 1.75, dune crest 2.0.
    w32(RECORD + REC_MENU_SLIDER_VALUE, 250)
    call(mu, PLUGIN_BASE + sym["forge_onImGuiRender"])
    check("Forge menu 250% derives move/animation/village/air",
          r32(PLUGIN_BASE + sym["g_move_percent"]) == 250 and
          abs(fb(PLUGIN_BASE + sym["g_move_multiplier"]) - 2.5) < 1e-6 and
          abs(fb(PLUGIN_BASE + sym["g_anim_multiplier"]) - 1.3) < 1e-6 and
          abs(fb(PLUGIN_BASE + sym["g_village_target"]) - 1.75) < 1e-6 and
          abs(fb(PLUGIN_BASE + sym["g_air_multiplier"]) - 2.0) < 1e-6,
          f"move={fb(PLUGIN_BASE + sym['g_move_multiplier'])} "
          f"anim={fb(PLUGIN_BASE + sym['g_anim_multiplier'])} "
          f"village={fb(PLUGIN_BASE + sym['g_village_target'])} "
          f"air={fb(PLUGIN_BASE + sym['g_air_multiplier'])}")
    before = r32(RECORD + REC_RATE_CALLS)
    update()
    check("menu 250%: onUpdate re-applies the stored rate and sets sprint target 2.5",
          r32(RECORD + REC_RATE_CALLS) > before and
          abs(fb(PLUGIN_BASE + sym["g_sprint_target"]) - 2.5) < 1e-6,
          f"calls={r32(RECORD + REC_RATE_CALLS)} target={fb(PLUGIN_BASE + sym['g_sprint_target'])}")

    ok, got = rate(PLAYER, 1.25)
    check("menu 250%: flat sprint animation target is 1.25 x 1.3 = 1.625",
          ok and abs(got - 1.625) < 1e-5, str(got))
    ok, got = rate2(PLAYER, 1.25)
    check("menu 250%: second motion slot gets the same target (1.625)",
          ok and abs(got - 1.625) < 1e-5, str(got))
    ok, mx, mz = root(PLAYER)
    expected_menu_flat = 2.5 * 1.25 / (1.25 * 1.3)
    check("menu 250%: flat ground delta compensation makes total speed 2.5x",
          ok and abs(mx - expected_menu_flat) < 1e-5 and abs(mz - expected_menu_flat) < 1e-5,
          f"{mx:.5f}, {mz:.5f}")
    ok, got = rate(PLAYER, 1.4)
    check("menu 250%: downhill rate 1.4 keeps the flat animation target (1.625)",
          ok and abs(got - 1.625) < 1e-5, str(got))
    ok, mx, mz = root(PLAYER)
    expected_menu_downhill = 2.5 * 1.4 / (1.25 * 1.3)
    check("menu 250%: downhill ground delta compensation makes total speed 2.5x",
          ok and abs(mx - expected_menu_downhill) < 1e-5 and abs(mz - expected_menu_downhill) < 1e-5,
          f"{mx:.5f}, {mz:.5f}")

    # Village at 250%: derived move 1.75, animation stays proportional (1.3).
    w32(PLAYER + 0x13C8, 1)
    w16(PLAYER + 0x2506, 2)
    w16(PLAYER + 0x250A, 0x03EA)
    update()
    ok, got = rate(PLAYER, 1.25)
    check("menu 250%: village animation target is 1.25 x 1.3 = 1.625",
          ok and abs(got - 1.625) < 1e-5, str(got))
    ok, got = rate2(PLAYER, 1.25)
    check("menu 250%: village second slot gets the same target (1.625)",
          ok and abs(got - 1.625) < 1e-5, str(got))
    ok, mx, mz = root(PLAYER)
    expected_menu_village = 1.75 * 1.25 / (1.25 * 1.3)
    check("menu 250%: village sprint total displacement is the derived 1.75x",
          ok and abs(mx - expected_menu_village) < 1e-5 and abs(mz - expected_menu_village) < 1e-5,
          f"{mx:.5f}, {mz:.5f}")
    w32(PLAYER + 0x13C8, 0)
    w16(PLAYER + 0x2506, 2)
    w16(PLAYER + 0x250A, 0x02)
    update()

    # Dune-crest air travel at 250%: derived 2.0x horizontal.
    w16(PLAYER + 0x2506, 4)
    w16(PLAYER + 0x250A, 0)
    wf(PLAYER + 0x40, 0.0)
    wf(PLAYER + 0x48, 0.0)
    update()
    wf(PLAYER + 0x40, 1.0)
    wf(PLAYER + 0x48, 1.0)
    update()
    check("menu 250%: dune-crest air displacement is the derived 2.0x",
          abs(fb(PLAYER + 0x40) - 2.0) < 1e-5 and abs(fb(PLAYER + 0x48) - 2.0) < 1e-5,
          f"{fb(PLAYER + 0x40):.5f}, {fb(PLAYER + 0x48):.5f}")
    w16(PLAYER + 0x2506, 2)
    w16(PLAYER + 0x250A, 0x02)
    wf(PLAYER + 0x40, 0.0)
    wf(PLAYER + 0x48, 0.0)
    update()
    update()
    rate(PLAYER, 1.25)

    # Back to the default for the remaining tests.
    w32(RECORD + REC_MENU_SLIDER_VALUE, 200)
    call(mu, PLUGIN_BASE + sym["forge_onImGuiRender"])
    check("Forge menu reset to 200 restores move 2.0 / animation 1.2 / village 1.5 / air 5/3",
          r32(PLUGIN_BASE + sym["g_move_percent"]) == 200 and
          abs(fb(PLUGIN_BASE + sym["g_move_multiplier"]) - 2.0) < 1e-6 and
          abs(fb(PLUGIN_BASE + sym["g_anim_multiplier"]) - 1.2) < 1e-6 and
          abs(fb(PLUGIN_BASE + sym["g_village_target"]) - 1.5) < 1e-6 and
          abs(fb(PLUGIN_BASE + sym["g_air_multiplier"]) - (5.0 / 3.0)) < 1e-5)
    update()
    rate(PLAYER, 1.25)

    # Climb: all climbing states seen in the 2026-12-28 logs.
    # R is NOT held: climbing only checks quest + out-of-combat.
    # Vertical B jump states get x3; ordinary vertical and horizontal
    # climbing both stay at their original displacement.
    set_input(0)
    boosted_climb = (0x2A, 0x2C)
    ordinary_climb = (0x08, 0x09, 0x0A, 0x0B, 0x0C, 0x1E, 0x1F, 0x20,
                      0x21, 0x22, 0x23, 0x27, 0x28, 0x29)
    edge_climb = (0x69, 0x8C)

    def enter_climb_baseline():
        # Leave climb first so the plugin resets its previous-position state,
        # then enter 0001:0008 as the new baseline (no scaling on that frame).
        w16(PLAYER + 0x2506, 1)
        w16(PLAYER + 0x250A, 0x00)
        update()
        w16(PLAYER + 0x250A, 0x08)
        wf(PLAYER + 0x40, 100.0)
        wf(PLAYER + 0x44, 200.0)
        wf(PLAYER + 0x48, 300.0)
        update()

    for act_no in boosted_climb:
        set_input(B)
        wf(PLAYER + 0x13E0, 80.0)
        enter_climb_baseline()
        w16(PLAYER + 0x2506, 1)
        w16(PLAYER + 0x250A, act_no)
        wf(PLAYER + 0x40, 100.0)
        wf(PLAYER + 0x44, 220.0)
        wf(PLAYER + 0x48, 300.0)
        wf(PLAYER + 0x13E0, 70.0)
        update()
        ok0, got0 = rate(PLAYER, 2.0)
        ok1, got1 = rate2(PLAYER, 2.0)
        check(f"climb chain 0001:{act_no:04x}: slot0 rate untouched",
              ok0 and abs(got0 - 2.0) < 1e-6, str(got0))
        check(f"climb chain 0001:{act_no:04x}: slot1 rate untouched",
              ok1 and abs(got1 - 2.0) < 1e-6, str(got1))
        check(f"climb chain 0001:{act_no:04x}: vertical jump x3 X/Y/Z",
              abs(fb(PLAYER + 0x40) - 100.0) < 1e-5 and
              abs(fb(PLAYER + 0x44) - 260.0) < 1e-5 and
              abs(fb(PLAYER + 0x48) - 300.0) < 1e-5,
              f"{fb(PLAYER + 0x40):.2f}, {fb(PLAYER + 0x44):.2f}, {fb(PLAYER + 0x48):.2f}")
        check(f"climb chain 0001:{act_no:04x}: stamina kept at baseline",
              abs(fb(PLAYER + 0x13E0) - 80.0) < 1e-5, str(fb(PLAYER + 0x13E0)))

    set_input(0)
    # Ordinary climb movement and edge/end transitions keep their original
    # displacement, while still getting the climbing stamina baseline.
    for act_no in ordinary_climb + edge_climb:
        wf(PLAYER + 0x13E0, 80.0)
        enter_climb_baseline()
        w16(PLAYER + 0x250A, act_no)
        wf(PLAYER + 0x40, 100.0)
        wf(PLAYER + 0x44, 220.0)
        wf(PLAYER + 0x48, 300.0)
        wf(PLAYER + 0x13E0, 70.0)
        update()
        ok0, got0 = rate(PLAYER, 2.0)
        ok1, got1 = rate2(PLAYER, 2.0)
        check(f"climb normal 0001:{act_no:04x}: slot0 rate untouched",
              ok0 and abs(got0 - 2.0) < 1e-6, str(got0))
        check(f"climb normal 0001:{act_no:04x}: slot1 rate untouched",
              ok1 and abs(got1 - 2.0) < 1e-6, str(got1))
        check(f"climb normal 0001:{act_no:04x}: vertical X/Y/Z unchanged",
              abs(fb(PLAYER + 0x40) - 100.0) < 1e-5 and
              abs(fb(PLAYER + 0x44) - 220.0) < 1e-5 and
              abs(fb(PLAYER + 0x48) - 300.0) < 1e-5,
              f"{fb(PLAYER + 0x40):.2f}, {fb(PLAYER + 0x44):.2f}, {fb(PLAYER + 0x48):.2f}")
        check(f"climb normal 0001:{act_no:04x}: stamina kept at baseline",
              abs(fb(PLAYER + 0x13E0) - 80.0) < 1e-5, str(fb(PLAYER + 0x13E0)))

    # Horizontal climbing: original displacement, whether or not B is pressed
    # (a horizontal B press must not become a 3x jump).
    for held in (0, B):
        set_input(0)
        enter_climb_baseline()
        set_input(held)
        w16(PLAYER + 0x250A, 0x22)
        wf(PLAYER + 0x40, 110.0)
        wf(PLAYER + 0x44, 200.0)
        wf(PLAYER + 0x48, 320.0)
        update()
        check(f"horizontal climb B={1 if held else 0}: X/Y/Z unchanged",
              abs(fb(PLAYER + 0x40) - 110.0) < 1e-5 and
              abs(fb(PLAYER + 0x44) - 200.0) < 1e-5 and
              abs(fb(PLAYER + 0x48) - 320.0) < 1e-5,
              f"{fb(PLAYER + 0x40):.2f}, {fb(PLAYER + 0x44):.2f}, {fb(PLAYER + 0x48):.2f}")

    # A fast vertical action state without B must NOT move climbing faster;
    # climbing stamina is still kept because stamina does not depend on B.
    set_input(0)
    wf(PLAYER + 0x13E0, 80.0)
    enter_climb_baseline()
    w16(PLAYER + 0x250A, 0x2A)
    wf(PLAYER + 0x40, 100.0)
    wf(PLAYER + 0x44, 220.0)
    wf(PLAYER + 0x48, 300.0)
    wf(PLAYER + 0x13E0, 70.0)
    update()
    check("fast climb state without B: X/Y/Z unchanged",
          abs(fb(PLAYER + 0x40) - 100.0) < 1e-5 and
          abs(fb(PLAYER + 0x44) - 220.0) < 1e-5 and
          abs(fb(PLAYER + 0x48) - 300.0) < 1e-5,
          f"{fb(PLAYER + 0x40):.2f}, {fb(PLAYER + 0x44):.2f}, {fb(PLAYER + 0x48):.2f}")
    check("fast climb state without B: stamina still kept at baseline",
          abs(fb(PLAYER + 0x13E0) - 80.0) < 1e-5, str(fb(PLAYER + 0x13E0)))

    # The game only exposes distinct jump states for upward (2a/2c); B while
    # climbing sideways/down/up keeps an ordinary action number.  A fresh B
    # press therefore gives a short synthetic jump burst over that motion.
    for act_no in (0x1E, 0x0B):
        set_input(0)
        enter_climb_baseline()
        set_input(B)
        w16(PLAYER + 0x250A, act_no)
        wf(PLAYER + 0x40, 100.0)
        wf(PLAYER + 0x44, 220.0)
        wf(PLAYER + 0x48, 300.0)
        update()
        check(f"B burst on ordinary 0001:{act_no:04x}: vertical X/Y/Z x3",
              abs(fb(PLAYER + 0x40) - 100.0) < 1e-5 and
              abs(fb(PLAYER + 0x44) - 260.0) < 1e-5 and
              abs(fb(PLAYER + 0x48) - 300.0) < 1e-5,
              f"{fb(PLAYER + 0x40):.2f}, {fb(PLAYER + 0x44):.2f}, {fb(PLAYER + 0x48):.2f}")

    # After the short burst expires, holding B must leave ordinary climbing
    # at its original speed (no continuous fast ordinary climb / early 001e).
    set_input(0)
    enter_climb_baseline()
    set_input(B)
    w16(PLAYER + 0x250A, 0x1E)
    wf(PLAYER + 0x40, 100.0)
    wf(PLAYER + 0x44, 200.0)
    wf(PLAYER + 0x48, 300.0)
    for _ in range(20):
        update()
    wf(PLAYER + 0x40, 100.0)
    wf(PLAYER + 0x44, 220.0)
    wf(PLAYER + 0x48, 300.0)
    update()
    check("ordinary 0001:001e with B held after burst: X/Y/Z unchanged",
          abs(fb(PLAYER + 0x40) - 100.0) < 1e-5 and
          abs(fb(PLAYER + 0x44) - 220.0) < 1e-5 and
          abs(fb(PLAYER + 0x48) - 300.0) < 1e-5,
          f"{fb(PLAYER + 0x40):.2f}, {fb(PLAYER + 0x44):.2f}, {fb(PLAYER + 0x48):.2f}")

    # Continuity: after moving up, sideways and down, a new jump must still
    # be boosted (the old version lost the effect after sideways/down input).
    set_input(0)
    cur = [100.0, 200.0, 300.0]
    enter_climb_baseline()
    continuity = (
        ("up normal", 0x0A, 0, (0.0, 20.0, 0.0), (1.0, 1.0, 1.0)),
        ("sideways normal", 0x22, 0, (10.0, 0.0, 20.0), (1.0, 1.0, 1.0)),
        ("down normal", 0x0B, 0, (0.0, -20.0, 0.0), (1.0, 1.0, 1.0)),
        ("jump after down", 0x2A, B, (0.0, 20.0, 0.0), (3.0, 3.0, 3.0)),
    )
    for label, act_no, held, delta, factor in continuity:
        set_input(held)
        w16(PLAYER + 0x250A, act_no)
        wf(PLAYER + 0x40, cur[0] + delta[0])
        wf(PLAYER + 0x44, cur[1] + delta[1])
        wf(PLAYER + 0x48, cur[2] + delta[2])
        update()
        expected = [cur[i] + delta[i] * factor[i] for i in range(3)]
        check(f"climb continuity ({label})",
              abs(fb(PLAYER + 0x40) - expected[0]) < 1e-5 and
              abs(fb(PLAYER + 0x44) - expected[1]) < 1e-5 and
              abs(fb(PLAYER + 0x48) - expected[2]) < 1e-5,
              f"{fb(PLAYER + 0x40):.2f}, {fb(PLAYER + 0x44):.2f}, {fb(PLAYER + 0x48):.2f}")
        cur = expected

    # Vertical B climb jump: Y and X/Z displacement x3, without R.
    for act_no in (0x2A, 0x2C):
        set_input(B)
        enter_climb_baseline()
        w16(PLAYER + 0x250A, act_no)
        wf(PLAYER + 0x40, 100.0)
        wf(PLAYER + 0x44, 220.0)
        wf(PLAYER + 0x48, 300.0)
        update()
        check(f"climb jump 0001:{act_no:04x} x3 X/Y/Z displacement without R",
              abs(fb(PLAYER + 0x40) - 100.0) < 1e-5 and
              abs(fb(PLAYER + 0x44) - 260.0) < 1e-5 and
              abs(fb(PLAYER + 0x48) - 300.0) < 1e-5,
              f"{fb(PLAYER + 0x40):.2f}, {fb(PLAYER + 0x44):.2f}, {fb(PLAYER + 0x48):.2f}")

    # The sideways fast state 2b is horizontal and stays at original speed,
    # not a vertical 3x jump.
    set_input(0)
    enter_climb_baseline()
    set_input(B)
    w16(PLAYER + 0x250A, 0x2B)
    wf(PLAYER + 0x40, 110.0)
    wf(PLAYER + 0x44, 200.0)
    wf(PLAYER + 0x48, 320.0)
    update()
    check("climb 0001:002b horizontal: X/Y/Z unchanged",
          abs(fb(PLAYER + 0x40) - 110.0) < 1e-5 and
          abs(fb(PLAYER + 0x44) - 200.0) < 1e-5 and
          abs(fb(PLAYER + 0x48) - 320.0) < 1e-5,
          f"{fb(PLAYER + 0x40):.2f}, {fb(PLAYER + 0x44):.2f}, {fb(PLAYER + 0x48):.2f}")

    # Jump animation rate is untripled (normal climb animation speed).
    ok0, got0 = rate(PLAYER, 2.0)
    ok1, got1 = rate2(PLAYER, 2.0)
    check("climb jump animation rates are not boosted",
          ok0 and ok1 and abs(got0 - 2.0) < 1e-6 and abs(got1 - 2.0) < 1e-6,
          f"{got0}, {got1}")

    # Holding R also does not change the climb multiplier.
    set_input(R | B)
    enter_climb_baseline()
    w16(PLAYER + 0x250A, 0x2A)
    wf(PLAYER + 0x40, 100.0)
    wf(PLAYER + 0x44, 220.0)
    wf(PLAYER + 0x48, 300.0)
    update()
    check("climb jump with R held: X/Y/Z still x3",
          abs(fb(PLAYER + 0x40) - 100.0) < 1e-5 and
          abs(fb(PLAYER + 0x44) - 260.0) < 1e-5 and
          abs(fb(PLAYER + 0x48) - 300.0) < 1e-5,
          f"{fb(PLAYER + 0x40):.2f}, {fb(PLAYER + 0x44):.2f}, {fb(PLAYER + 0x48):.2f}")

    # Monster aggro (out of combat gate closed): no jump scaling, even with B.
    set_input(B)
    enter_climb_baseline()
    w16(PLAYER + 0x250A, 0x2A)
    w32(INFO + 0x254, 1)
    wf(PLAYER + 0x40, 100.0)
    wf(PLAYER + 0x44, 220.0)
    wf(PLAYER + 0x48, 300.0)
    update()
    check("climb jump with monster aggro: X/Y/Z unchanged",
          abs(fb(PLAYER + 0x40) - 100.0) < 1e-5 and
          abs(fb(PLAYER + 0x44) - 220.0) < 1e-5 and
          abs(fb(PLAYER + 0x48) - 300.0) < 1e-5,
          f"{fb(PLAYER + 0x40):.2f}, {fb(PLAYER + 0x44):.2f}, {fb(PLAYER + 0x48):.2f}")
    w32(INFO + 0x254, 0)

    # Infinite stamina through the climb jump without R: restore the baseline.
    set_input(B)
    wf(PLAYER + 0x13E0, 80.0)
    enter_climb_baseline()
    w16(PLAYER + 0x250A, 0x2A)
    wf(PLAYER + 0x40, 100.0)
    wf(PLAYER + 0x44, 220.0)
    wf(PLAYER + 0x48, 300.0)
    wf(PLAYER + 0x13E0, 70.0)   # simulated stamina debit from the jump
    update()
    check("climb jump restores stamina to the pre-jump baseline",
          abs(fb(PLAYER + 0x13E0) - 80.0) < 1e-5, str(fb(PLAYER + 0x13E0)))
    check("climb jump still x3 X/Y/Z while restoring stamina",
          abs(fb(PLAYER + 0x40) - 100.0) < 1e-5 and
          abs(fb(PLAYER + 0x44) - 260.0) < 1e-5 and
          abs(fb(PLAYER + 0x48) - 300.0) < 1e-5,
          f"{fb(PLAYER + 0x40):.2f}, {fb(PLAYER + 0x44):.2f}, {fb(PLAYER + 0x48):.2f}")

    # Standing after climbing is never scaled.
    set_input(0)
    enter_climb_baseline()
    w16(PLAYER + 0x250A, 0x00)
    wf(PLAYER + 0x40, 110.0)
    wf(PLAYER + 0x44, 205.0)
    wf(PLAYER + 0x48, 320.0)
    update()
    check("standing 0001:0000 after climbing: X/Y/Z unchanged",
          abs(fb(PLAYER + 0x40) - 110.0) < 1e-5 and
          abs(fb(PLAYER + 0x44) - 205.0) < 1e-5 and
          abs(fb(PLAYER + 0x48) - 320.0) < 1e-5,
          f"{fb(PLAYER + 0x40):.2f}, {fb(PLAYER + 0x44):.2f}, {fb(PLAYER + 0x48):.2f}")

    print(f"\n{sum(checks)}/{len(checks)} checks passed")
    return 0 if all(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
