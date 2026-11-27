"""Prove, from the built ELF, which direction a helper asks the coprocessor to move data.

The helper reaches the coprocessor only through `sen_dma_transfer(dir, src, dst, size)`,
where dir 0 reads from the CP and dir 1 writes to it. At the source level a read-only
level has no write callback, but a reviewer should not have to trust that. This maps the
PLT entry for sen_dma_transfer, finds every branch to it, and reads the constant loaded
into w0/x0 on each path.

  python check_no_cp_write.py libJit_c2_level34_burst15_c2_v1.so
  python check_no_cp_write.py --expect write libJit_c2_level32_burst15_c2_v1.so

Needs pyelftools and capstone (the emulator venv has both). Exit 0 if the directions
found are exactly what was expected: read-only means only 0; a write build means 1 is
present and nothing outside {0, 1}.
"""
import sys
from pathlib import Path

from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM
from capstone.arm64 import ARM64_OP_IMM, ARM64_OP_MEM, ARM64_OP_REG
from elftools.elf.elffile import ELFFile

SYMBOL = "sen_dma_transfer"
PLT_ENTRY = 16


def plt_symbols(elf):
    """{plt_entry_address: symbol_name} for the .rela.plt entries."""
    sec = elf.get_section_by_name(".rela.plt")
    plt = elf.get_section_by_name(".plt")
    if sec is None or plt is None:
        return {}
    symtab = elf.get_section(sec["sh_link"])
    got = {}
    for rel in sec.iter_relocations():
        if rel["r_info_sym"]:
            got[rel["r_offset"]] = symtab.get_symbol(rel["r_info_sym"]).name
    md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    md.detail = True
    out = {}
    page = {}
    for ins in md.disasm(plt.data(), plt["sh_addr"]):
        entry = ins.address - (ins.address - plt["sh_addr"]) % PLT_ENTRY
        if ins.mnemonic == "adrp" and len(ins.operands) > 1 and ins.operands[1].type == ARM64_OP_IMM:
            page[entry] = ins.operands[1].imm
        elif ins.mnemonic in ("ldr", "add") and len(ins.operands) > 1 and ins.operands[1].type == ARM64_OP_MEM:
            addr = page.get(entry, 0) + ins.operands[1].mem.disp
            if addr in got:
                out[entry] = got[addr]
    return out


def exec_sections(elf):
    for sec in elf.iter_sections():
        if sec["sh_type"] == "SHT_PROGBITS" and sec["sh_flags"] & 0x4:
            yield sec.name, sec["sh_addr"], sec.data()


CF = {"b", "bl", "br", "blr", "ret", "cbz", "cbnz", "tbz", "tbnz"}


def register_name(md, ins, index):
    if len(ins.operands) > index and ins.operands[index].type == ARM64_OP_REG:
        return ins.reg_name(ins.operands[index].reg)
    return ""


def call_sites(lib):
    """(call sites, indirect branches outside .plt). The latter must be empty for a certifiable build."""
    with open(lib, "rb") as f:
        elf = ELFFile(f)
        plts = {a: n for a, n in plt_symbols(elf).items() if n == SYMBOL}
        if not plts:
            raise SystemExit("%s has no PLT entry for %s" % (lib.name, SYMBOL))
        md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
        md.detail = True
        sites, indirect = [], []
        for secname, addr, data in exec_sections(elf):
            insns = list(md.disasm(data, addr))
            if sum(i.size for i in insns) != len(data):
                raise SystemExit("%s: %s did not disassemble completely; refusing to certify"
                                 % (lib.name, secname))
            for i, ins in enumerate(insns):
                if not secname.startswith(".plt") and ins.mnemonic in ("br", "blr"):
                    indirect.append((ins.address, ins.mnemonic))
                if ins.mnemonic not in ("bl", "b"):
                    continue
                if not ins.operands or ins.operands[0].type != ARM64_OP_IMM:
                    continue
                if ins.operands[0].imm not in plts:
                    continue
                value = None
                for back in reversed(insns[max(0, i - 12):i]):
                    if back.mnemonic in CF:
                        break                       # do not cross a control-flow boundary
                    if back.mnemonic not in ("mov", "movz", "movn", "orr"):
                        continue
                    reg = register_name(md, back, 0)
                    if reg not in ("x0", "w0") or len(back.operands) < 2:
                        continue
                    src = back.operands[1]
                    if src.type == ARM64_OP_IMM:
                        value = src.imm
                        break
                    if src.type == ARM64_OP_REG and back.reg_name(src.reg) in ("wzr", "xzr"):
                        value = 0
                        break
                sites.append((ins.address, value))
        return sites, indirect


def main():
    args = sys.argv[1:]
    expect = "read"
    if args and args[0] == "--expect":
        expect = args[1]
        args = args[2:]
    if len(args) != 1:
        raise SystemExit("usage: check_no_cp_write.py [--expect read|write] <library.so>")
    lib = Path(args[0])
    sites, indirect = call_sites(lib)
    if indirect:
        raise SystemExit("FAIL: %s has indirect branches outside .plt at %s; refusing to certify"
                         % (lib.name, ", ".join("%#x %s" % p for p in indirect)))
    if not sites:
        raise SystemExit("%s: no call to %s found; the scan is wrong" % (lib.name, SYMBOL))
    for addr, value in sites:
        print("%s: call at 0x%x loads w0=%s" % (lib.name, addr, "unresolved" if value is None else value))
    if any(v is None for _, v in sites):
        raise SystemExit("FAIL: at least one call site's direction could not be resolved")
    values = {v for _, v in sites}
    expected_calls = 1 if expect == "read" else 2
    if len(sites) != expected_calls:
        raise SystemExit("FAIL: %s has %d %s call sites, expected %d"
                         % (lib.name, len(sites), SYMBOL, expected_calls))
    if expect == "read":
        if values != {0}:
            raise SystemExit("FAIL: %s asks for directions %r, but a read-only build may only use 0"
                             % (lib.name, sorted(values)))
        print("PASS: every %s call in %s asks for a CP read (w0=0)" % (SYMBOL, lib.name))
    else:
        if 1 not in values or not values <= {0, 1}:
            raise SystemExit("FAIL: expected a write build with 1 and only {0,1}, got %r"
                             % sorted(values))
        print("PASS: %s has both read and write calls %r" % (lib.name, sorted(values)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
