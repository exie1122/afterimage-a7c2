"""Run the built level 32/33 libraries in Unicorn against a model camera. Offline; no camera.

  work/venv/Scripts/python.exe -I -B emu_code_write.py

The kit's emu_c2_write.py drives the whole A7C II port, but it needs helper/emu_built.py and build/parse_dmmcfg.py, which the
public kit does not ship. This is a focused harness for the code-write levels only: it loads the built .so, resolves the three
libsencore imports, models the syscalls the helper makes (open/write/close, /dev/mem mmap, geteuid), and serves the one 64-byte
coprocessor line through sen_dma_transfer. It is not a substitute for the full emulator, which is why the design still says
"deployable": false.

It runs against the real built libraries:
  - the read-only inspection build (level 34) on a stock line and on a changed
    line: reads and classifies, writes nothing (and the build has no write path);
  - put back on a stock line (the old read-only check): reads and checks the
    guards, reports NOTHING TO DO, and writes nothing;
  - apply on a stock line: reads first, writes exactly one line, only the two site bytes change, reports DONE;
  - apply again: NOTHING TO DO, no write;
  - put back a patched line: one line write, the line is stock again byte for byte;
  - a drifted guard byte beside the site: every write is refused;
  - a write that lands but reports failure: the helper rolls the line back to stock.

usage: emu_code_write.py libJit_c2_level32_burst15_c2_v1.so \
           libJit_c2_level33_burst15_c2_v1.so libJit_c2_level34_burst15_c2_v1.so
"""
import re
import struct
import sys
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import (Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE,
                     UC_PROT_ALL, UC_PROT_READ, UC_PROT_WRITE, UC_PROT_EXEC)
from unicorn.arm64_const import (UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2,
                                 UC_ARM64_REG_X3, UC_ARM64_REG_X4, UC_ARM64_REG_X5,
                                 UC_ARM64_REG_X8, UC_ARM64_REG_X30, UC_ARM64_REG_SP,
                                 UC_ARM64_REG_PC)

HERE = Path(__file__).resolve().parent
HEADER = HERE.parent / "helper" / "expected_code_burst15_c2_v1.h"

ELF_BASE = 0x10000000
STUB_BASE = 0x20000000
SENTINEL = 0x30000000
PHYS = 0x400000000
STACK = 0x700000000000
STACK_SIZE = 0x100000
CP_LO, CP_HI = 0x108000, 0x10000000

IMPORTS = ("_Z9dmm_allocjPj", "_Z8dmm_freej", "sen_dma_transfer")


def header_line():
    text = HEADER.read_text(encoding="utf8")
    m = re.search(r"\{ (0x[0-9a-f]+)UL, (\d+), (\d+), \{ (.*?) \}, \{ (.*?) \}, \{ (.*?) \} \},", text, re.S)
    if not m:
        raise SystemExit("no site row in %s" % HEADER)
    addr = int(m.group(1), 16)
    off = int(m.group(3))
    stock = bytes(int(x, 16) for x in re.findall(r"0x([0-9a-f]{2})", m.group(4)))
    changed = bytes(int(x, 16) for x in re.findall(r"0x([0-9a-f]{2})", m.group(5)))
    line = bytes(int(x, 16) for x in re.findall(r"0x([0-9a-f]{2})", m.group(6)))
    return addr, off, stock, changed, line


class Model:
    def __init__(self, cp, allowed, fail_writes=0):
        self.cp = cp
        self.allowed = allowed
        self.out = bytearray()
        self.reads = 0
        self.writes = 0
        self.attempts = 0          # every direction-1 request, before validation
        self.fail_writes = fail_writes   # apply the write, then report failure
        self.bad = None
        self.fds = 3

    def read_cp(self, addr, n):
        self.reads += 1
        return bytes(self.cp.get(addr + i, 0) for i in range(n))

    def write_cp(self, addr, data):
        for i, v in enumerate(data):
            a = addr + i
            old = self.cp.get(a)
            if old != v and v not in self.allowed.get(a, ()):
                self.bad = "write %#x: %#x -> %#x is not a listed site byte" % (a, old, v)
                return False
        self.cp.update({addr + i: v for i, v in enumerate(data)})
        if self.fail_writes:
            self.fail_writes -= 1
            return False
        self.writes += 1
        return True


def load(uc, path):
    with open(path, "rb") as f:
        elf = ELFFile(f)
        loads = [s for s in elf.iter_segments() if s["p_type"] == "PT_LOAD"]
        lo = min(ELF_BASE + s["p_vaddr"] for s in loads) & ~0xFFF
        hi = max(ELF_BASE + s["p_vaddr"] + s["p_memsz"] for s in loads)
        hi = (hi + 0xFFF) & ~0xFFF
        uc.mem_map(lo, hi - lo, UC_PROT_ALL)
        for s in loads:
            uc.mem_write(ELF_BASE + s["p_vaddr"], s.data())
        stubs = {name: STUB_BASE + 16 * i for i, name in enumerate(IMPORTS)}
        for secname in (".rela.dyn", ".rela.plt"):
            sec = elf.get_section_by_name(secname)
            if sec is None:
                continue
            symtab = elf.get_section(sec["sh_link"])
            for rel in sec.iter_relocations():
                off = ELF_BASE + rel["r_offset"]
                typ = rel["r_info_type"]
                sym = symtab.get_symbol(rel["r_info_sym"]) if rel["r_info_sym"] else None
                if typ == 1027:
                    val = ELF_BASE + rel["r_addend"]
                elif typ in (1025, 1026):
                    val = stubs[sym.name]
                elif typ == 257:
                    val = (ELF_BASE + sym["st_value"] if sym else 0) + rel["r_addend"]
                else:
                    raise SystemExit("unhandled relocation %d" % typ)
                uc.mem_write(off, struct.pack("<Q", val))
        sec = elf.get_section_by_name(".init_array")
        if sec is None:
            raise SystemExit("no .init_array")
        addr = ELF_BASE + sec["sh_addr"]
        ctors = [struct.unpack("<Q", uc.mem_read(addr + i, 8))[0]
                 for i in range(0, sec["sh_size"], 8)]
    return [c for c in ctors if c], stubs


def run(lib, model, ctor_count=1):
    uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    ctors, stubs = load(uc, lib)
    stub_by_addr = {a: n for n, a in stubs.items()}
    uc.mem_map(STUB_BASE, 0x1000, UC_PROT_ALL)
    for a in stubs.values():
        uc.mem_write(a, struct.pack("<I", 0xD65F03C0))          # ret
    uc.mem_map(SENTINEL, 0x1000, UC_PROT_ALL)
    uc.mem_write(SENTINEL, struct.pack("<I", 0xD4200000))      # brk #0
    uc.mem_map(STACK, STACK_SIZE, UC_PROT_ALL)
    uc.reg_write(UC_ARM64_REG_SP, STACK + STACK_SIZE - 0x100)
    uc.reg_write(UC_ARM64_REG_X30, SENTINEL)

    def x(n):
        return uc.reg_read(n)

    def imp(uc, address):
        name = stub_by_addr[address]
        if name == "_Z9dmm_allocjPj":
            uc.mem_write(x(UC_ARM64_REG_X1), struct.pack("<I", 1))
            ret = PHYS
        elif name == "_Z8dmm_freej":
            ret = 0
        else:
            d, src, dst, n = x(UC_ARM64_REG_X0), x(UC_ARM64_REG_X1), x(UC_ARM64_REG_X2), x(UC_ARM64_REG_X3)
            cp_addr = src if d == 0 else dst
            if d == 1:
                model.attempts += 1
            if (d not in (0, 1) or n != 64 or cp_addr & 63 or (dst if d == 0 else src) & 63
                    or not (CP_LO <= cp_addr and cp_addr + n <= CP_HI)):
                model.bad = "transfer dir %d src %#x dst %#x size %d" % (d, src, dst, n)
                ret = 1
            elif d == 0:
                uc.mem_write(dst, model.read_cp(src, n))
                ret = 0
            else:
                ret = 0 if model.write_cp(dst, bytes(uc.mem_read(src, n))) else 1
        uc.reg_write(UC_ARM64_REG_X0, ret)
        uc.reg_write(UC_ARM64_REG_PC, x(UC_ARM64_REG_X30))

    def code(uc, address, size, _):
        if STUB_BASE <= address < STUB_BASE + 0x1000:
            imp(uc, address)
            return
        insn = struct.unpack("<I", uc.mem_read(address, 4))[0]
        if insn != 0xD4000001:                                   # svc #0
            return
        nr = x(UC_ARM64_REG_X8)
        if nr == 56:                                             # openat
            ret = model.fds
            model.fds += 1
        elif nr == 64:                                           # write
            buf, count = x(UC_ARM64_REG_X1), x(UC_ARM64_REG_X2)
            model.out += bytes(uc.mem_read(buf, count))
            ret = count
        elif nr in (57, 61, 63, 175, 215):                       # close, getdents, read, geteuid, munmap
            ret = 0
        elif nr == 222:                                          # mmap
            length, off = x(UC_ARM64_REG_X1), x(UC_ARM64_REG_X5)
            base = off & ~0xFFF
            span = (off - base + length + 0xFFF) & ~0xFFF
            uc.mem_map(base, span, UC_PROT_ALL)
            ret = off
        else:
            ret = -1
        uc.reg_write(UC_ARM64_REG_X0, ret)
        uc.reg_write(UC_ARM64_REG_PC, address + 4)

    uc.hook_add(UC_HOOK_CODE, code)
    for ctor in ctors[:ctor_count]:
        uc.emu_start(ctor, SENTINEL, count=50_000_000)
        if model.bad:
            return model
    return model


def main():
    if len(sys.argv) != 4:
        raise SystemExit("usage: emu_code_write.py <level32.so> <level33.so> <level34.so>")
    addr, off, stock, changed, line = header_line()
    fails = []

    def ok(cond, text):
        print(("PASS  " if cond else "FAIL  ") + text)
        if not cond:
            fails.append(text)

    def fresh():
        cp = {addr + i: b for i, b in enumerate(line)}
        allowed = {addr + i: (stock[i], changed[i]) for i in range(len(stock))}
        return cp, allowed

    def run_model(lib, cp, allowed, **kw):
        m = run(lib, Model(cp, allowed, **kw))
        return m, m.out.decode("utf8", "replace")

    # 0a. the read-only inspection build on a stock line: reads only, no write path at all
    cp3, allowed3 = fresh()
    m3i, text3i = run_model(sys.argv[3], cp3, allowed3)
    ok(m3i.bad is None, "level 34 ran on stock without an illegal transfer (%s)" % m3i.bad)
    ok("== level 34: inspect the code line of burst15_c2_v1 (read only)" in text3i, "level 34 header printed")
    ok("checks passed: the bytes beside the site are as expected" in text3i, "level 34 guard check passed")
    ok("site 0x004a0340: holds the stock bytes" in text3i, "level 34 saw the stock bytes")
    ok("READ ONLY: no byte was written" in text3i, "level 34 reported read only")
    ok(m3i.reads == 1, "level 34 read the line once (reads=%d)" % m3i.reads)
    ok(m3i.writes == 0 and m3i.attempts == 0, "level 34 made no write and no write request")
    ok(all(cp3[addr + i] == line[i] for i in range(64)), "level 34 left the line unchanged")

    # 0b. the same build on a changed line still only reads
    cp3b = {addr + i: b for i, b in enumerate(line)}
    for i in range(off, off + len(stock)):
        cp3b[addr + i] = changed[i - off]
    m3c, text3c = run_model(sys.argv[3], cp3b, allowed3)
    ok("site 0x004a0340: holds the new bytes" in text3c, "level 34 saw the new bytes")
    ok(m3c.writes == 0 and m3c.attempts == 0, "level 34 made no write request on a changed line")

    # 0c. put back on a stock line: reads and guards only, no write anywhere
    cp0, allowed0 = fresh()
    m0, text0 = run_model(sys.argv[2], cp0, allowed0)
    ok(m0.bad is None, "level 33 on stock made no illegal transfer (%s)" % m0.bad)
    ok("checks passed: the bytes beside the sites are as expected" in text0, "level 33 on stock checked the guards")
    ok("NOTHING TO DO: every site already holds the target bytes" in text0, "level 33 on stock reported NOTHING TO DO")
    ok(m0.reads >= 1, "level 33 on stock read the line (reads=%d)" % m0.reads)
    ok(m0.writes == 0, "level 33 on stock made no write")
    ok("pass 2" not in text0 and "undo:" not in text0, "level 33 on stock never reached pass 2 or undo")
    ok(all(cp0[addr + i] == line[i] for i in range(64)), "level 33 on stock left the line unchanged")

    # 1. apply on a stock line
    cp, allowed = fresh()
    m, text = run_model(sys.argv[1], cp, allowed)
    ok(m.bad is None, "level 32 ran without an illegal transfer (%s)" % m.bad)
    ok("== level 32: apply the code line of burst15_c2_v1" in text, "level 32 header printed")
    ok("checks passed: the bytes beside the sites are as expected" in text, "level 32 guard check passed")
    ok("DONE: every site holds the target bytes (apply)" in text, "level 32 reported DONE")
    ok(m.reads >= 2, "level 32 read the line before writing (reads=%d)" % m.reads)
    ok(m.writes == 1, "level 32 made one line write")
    ok(bytes(cp[addr + i] for i in range(2)) == changed, "the two site bytes are new")
    ok(all(cp[addr + i] == (changed if off <= i < off + len(stock) else line)[i]
           for i in range(64)), "only the site bytes changed in the line")

    # 2. apply again: idempotent, no write
    m2, text2 = run_model(sys.argv[1], cp, allowed)
    ok(m2.bad is None, "second apply made no illegal transfer (%s)" % m2.bad)
    ok("NOTHING TO DO: every site already holds the target bytes" in text2, "second apply reported NOTHING TO DO")
    ok(m2.writes == 0, "second apply made no write")

    # 3. put back to stock
    m3, text3 = run_model(sys.argv[2], cp, allowed)
    ok(m3.bad is None, "level 33 ran without an illegal transfer (%s)" % m3.bad)
    ok("DONE: every site holds the target bytes (put back)" in text3, "level 33 reported DONE")
    ok(m3.writes == 1, "level 33 made one line write")
    ok(all(cp[addr + i] == line[i] for i in range(64)), "the line is stock again, byte for byte")

    # 4. guard drift: a byte beside the site differs, so nothing may be written
    cp4, allowed4 = fresh()
    guard = next(i for i in range(64) if not off <= i < off + len(stock))
    cp4[addr + guard] ^= 0x5a
    before4 = dict(cp4)
    m4, text4 = run_model(sys.argv[1], cp4, allowed4)
    ok(m4.writes == 0 and cp4 == before4, "a drifted guard byte blocks every write")
    ok("is not as expected; nothing is written" in text4, "guard drift reported as such")

    # 5. a write that lands but reports failure must be undone
    cp5, allowed5 = fresh()
    m5, text5 = run_model(sys.argv[1], cp5, allowed5, fail_writes=1)
    ok("NOT DONE: a step failed" in text5, "write failure reported NOT DONE")
    ok(all(cp5[addr + i] == line[i] for i in range(64)), "a failed write is rolled back to stock")

    print("\nALL PASS" if not fails else "\n%d FAILED" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
