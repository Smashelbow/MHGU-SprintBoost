"""Build the SprintBoost Forge plugin NRO.

Works both from a workspace checkout (project root -> ./romfs/nativeNX/plugins/)
and from the original workspace layout (.research/sprint-boost-src -> mods/SprintBoost).
"""

import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys

PROJECT = Path(__file__).resolve().parent
SOURCE = PROJECT / "src"
BUILD = PROJECT / "build"
OUTPUT = BUILD / "sprint_boost.nro"
if (PROJECT / "romfs").is_dir():
    MOD_NRO = PROJECT / "romfs" / "nativeNX" / "plugins" / "sprint_boost.nro"
else:
    MOD_NRO = PROJECT.parent.parent / "mods" / "SprintBoost" / "romfs" / "nativeNX" / "plugins" / "sprint_boost.nro"


def page_aligned(length: int) -> int:
    return (length + 4095) & ~4095


def elf_to_nro(elf: bytes) -> bytes:
    header = struct.unpack_from("<16sHHIIIIIHHHHHH", elf)
    if not header[0].startswith(b"\x7fELF\x01\x01\x01") or header[2] != 40:
        raise ValueError("expected little-endian ARM ELF32")
    segments = []
    for index in range(header[10]):
        offset = header[5] + index * header[9]
        kind, start, address, _, stored, mapped, flags, _ = struct.unpack_from("<8I", elf, offset)
        if kind == 1:
            if stored > mapped or start + stored > len(elf):
                raise ValueError("invalid ELF load segment extent")
            segments.append((address, start, stored, mapped, flags))
    segments.sort()
    if [segment[4] for segment in segments] != [5, 4, 6]:
        raise ValueError("expected executable, read-only and writable load segments")
    image = bytearray()
    locations = []
    for address, start, stored, mapped, _ in segments:
        if address != len(image):
            raise ValueError("load segments must be contiguous after page alignment")
        padding = page_aligned(stored) - stored
        image.extend(elf[start:start + stored])
        image.extend(bytes(padding))
        locations.extend((address, stored + padding))
    module_offset, = struct.unpack_from("<I", image, 4)
    if module_offset < 0x80 or image[module_offset:module_offset + 4] != b"MOD0":
        raise ValueError("invalid NRO module record")
    writable_size = segments[-1][3]
    bss_size = page_aligned(writable_size) - locations[-1]
    struct.pack_into("<4sIII6III", image, 0x10, b"NRO0", 0, len(image), 0, *locations, bss_size, 0)
    image[0x40:0x60] = b"MHGU.SprintBoost.v1".ljust(32, b"\0")
    return bytes(image)


def find_tool():
    candidates = []
    if os.environ.get("ZIG"):
        candidates.append(Path(os.environ["ZIG"]))
    zig = shutil.which("zig")
    if zig:
        candidates.append(Path(zig))
    candidates.append(Path(r"C:\gu\.tools\zig\ziglang\zig.exe"))
    for candidate in candidates:
        if candidate.is_file():
            return "zig", str(candidate)
    compiler = os.environ.get("ARM_CC") or shutil.which("arm-none-eabi-gcc")
    if compiler:
        return "gcc", compiler
    raise FileNotFoundError("Need zig on PATH (or set ZIG) or ARM_CC / arm-none-eabi-gcc")


def build():
    BUILD.mkdir(parents=True, exist_ok=True)
    elf = BUILD / "sprint_boost.elf"
    kind, tool = find_tool()
    obj_c = BUILD / "sprint_boost.o"
    obj_ui = BUILD / "sprint_ui.o"
    obj_s = BUILD / "nro_start.o"
    common = [
        "-std=gnu11", "-O2", "-fPIC", "-ffreestanding", "-fno-builtin", "-ffp-contract=off",
        "-fno-tree-vectorize", "-fno-tree-slp-vectorize",
        "-fno-stack-protector", "-fno-unwind-tables", "-fno-asynchronous-unwind-tables",
        "-fvisibility=hidden", "-g0", "-ffunction-sections", "-fdata-sections",
        "-Wall", "-Wextra", "-Werror",
    ]
    if kind == "zig":
        # The game's SetMotionRate takes its float in s0 (hard-float AAPCS).
        # The hook detour and every call to the original must use the same ABI;
        # a softfp detour would overwrite s0 and freeze the motion.
        hard = ["--target=arm-freestanding-eabihf", "-mcpu=cortex_a15", "-marm", "-mfpu=vfpv3-d16", "-mfloat-abi=hard"]
        # Forge's cimgui bridge is softfp, so only the menu UI is softfp.
        soft = ["--target=arm-freestanding-eabi", "-mcpu=cortex_a15", "-marm", "-mfpu=vfpv3-d16", "-mfloat-abi=softfp"]
        subprocess.run([
            tool, "cc", *hard, *common, "-c", str(SOURCE / "sprint_boost.c"), "-o", str(obj_c),
        ], check=True)
        subprocess.run([
            tool, "cc", *soft, *common, "-c", str(SOURCE / "sprint_ui.c"), "-o", str(obj_ui),
        ], check=True)
        subprocess.run([tool, "cc", *soft, "-g0", "-c", str(SOURCE / "nro_start.S"), "-o", str(obj_s)], check=True)
        subprocess.run([
            tool, "ld.lld", "-m", "armelf", "-T", str(SOURCE / "nro.ld"),
            "-shared", "--gc-sections", "--hash-style=both",
            "--version-script=" + str(SOURCE / "exports.map"),
            "--build-id=none", "-z", "noexecstack", "-z", "max-page-size=0x1000",
            str(obj_s), str(obj_c), str(obj_ui), "-o", str(elf),
        ], check=True)
    else:
        hard = ["-mcpu=cortex-a15", "-marm", "-mfpu=vfpv3-d16", "-mfloat-abi=hard"]
        soft = ["-mcpu=cortex-a15", "-marm", "-mfpu=vfpv3-d16", "-mfloat-abi=softfp"]
        subprocess.run([
            tool, *hard, *common, "-c", str(SOURCE / "sprint_boost.c"), "-o", str(obj_c),
        ], check=True)
        subprocess.run([
            tool, *soft, *common, "-c", str(SOURCE / "sprint_ui.c"), "-o", str(obj_ui),
        ], check=True)
        subprocess.run([tool, *soft, "-g0", "-c", str(SOURCE / "nro_start.S"), "-o", str(obj_s)], check=True)
        subprocess.run([
            tool, "-nostdlib", "-shared", str(obj_s), str(obj_c), str(obj_ui),
            "-Wl,-T," + str(SOURCE / "nro.ld"), "-Wl,--hash-style=both",
            "-Wl,--version-script=" + str(SOURCE / "exports.map"),
            "-Wl,--build-id=none", "-Wl,-z,noexecstack", "-Wl,-init,init,-fini,fini",
            "-o", str(elf),
        ], check=True)
    nro = elf_to_nro(elf.read_bytes())
    OUTPUT.write_bytes(nro)
    MOD_NRO.parent.mkdir(parents=True, exist_ok=True)
    MOD_NRO.write_bytes(nro)
    print(f"wrote {OUTPUT} ({len(nro)} bytes)")
    print(f"installed {MOD_NRO}")


if __name__ == "__main__":
    try:
        build()
    except Exception as exc:
        print(f"build failed: {exc}", file=sys.stderr)
        raise
