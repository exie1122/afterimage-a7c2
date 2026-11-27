"""Offline tests for the level 32/33 delivery of the burst15_c2_v1 code patch.

These run on any machine with Python and the pinned cpapp-b.bin. They check
three things that must agree:

  * the design record (burst/designs/burst15_c2_v1.json),
  * the generated header the camera helper includes
    (helper/expected_code_burst15_c2_v1.h),
  * the pinned image itself.

Then they run a small Python model of the guarded 64-byte-line read/modify/write
against a copy of the image: apply, apply again, undo, guard drift, a foreign
site, and a lost write. The C helper uses the same algorithm through
helper_c2/code_write_core.h, which has its own host test
(helper_c2/test_code_write_core.c).

    python3 -B burst/test_delivery.py

Nothing here touches a camera. It also checks that the two built libraries in
helper_c2 match the SHA-256 pins in c2_level_run.py when they are present; the
libraries themselves are run against a model camera by
helper_c2/emu_code_write.py, which needs Unicorn.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DESIGN = REPO / "burst" / "designs" / "burst15_c2_v1.json"
TOOLS = REPO / "windows" / "tools" / "camera_tests" / "CT6_memory_read_check"
HEADER = TOOLS / "helper" / "expected_code_burst15_c2_v1.h"
GENERATOR = TOOLS / "helper_c2" / "gen_code_write.py"
BASE = 0x108000
LINE = 64


def find_image():
    override = os.environ.get("A7C2_CP_IMAGE")
    if override:
        return Path(override)
    return (REPO.parent / "sony-a7cii-research-15fps-audit" / "artifacts" / "bin" / "cpapp-b.bin")


IMAGE = find_image()
HAVE_IMAGE = IMAGE.is_file()


def load_generator():
    spec = importlib.util.spec_from_file_location("gen_code_write", GENERATOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def parse_header(text):
    def one(name):
        m = re.search(r"^#define %s (.+)$" % name, text, re.M)
        return m.group(1).strip().strip('"') if m else None

    def bytes_of(s):
        return bytes(int(x, 16) for x in re.findall(r"0x([0-9a-f]{2})", s))

    m = re.search(r"\{ (0x[0-9a-f]+)UL, (\d+), (\d+), \{ (.*?) \}, \{ (.*?) \}, \{ (.*?) \} \},",
                  text, re.S)
    if not m:
        raise AssertionError("the header has no site row")
    return {
        "design": one("CODE_DESIGN"),
        "image_sha256": one("CODE_IMAGE_SHA256"),
        "patched_sha256": one("CODE_PATCHED_SHA256"),
        "base": int(one("CODE_BASE").rstrip("UL"), 16),
        "line_len": int(one("CODE_LINE")),
        "site": {
            "address": int(m.group(1), 16),
            "len": int(m.group(2)),
            "line_off": int(m.group(3)),
            "stock": bytes_of(m.group(4)),
            "changed": bytes_of(m.group(5)),
            "line": bytes_of(m.group(6)),
        },
    }


# --- a small Python model of helper_c2/code_write_core.h ---------------------

def _line_base(a):
    return a & ~(LINE - 1)


def _state(image, site):
    line = image[_line_base(site["address"]) - BASE:][:LINE]
    p = line[site["line_off"]:site["line_off"] + site["len"]]
    if p == site["stock"]:
        return "stock"
    if p == site["changed"]:
        return "changed"
    return "other"


def _guard_ok(image, site):
    line = image[_line_base(site["address"]) - BASE:][:LINE]
    for i in range(LINE):
        if not (site["line_off"] <= i < site["line_off"] + site["len"]):
            if line[i] != site["line"][i]:
                return False
    return True


def run(image, site, direction=0, fail_write=False, drop_write=False):
    """Return (verdict, writes). The image is a bytearray and is changed in place."""
    want, have = ("stock", "changed") if direction else ("changed", "stock")
    writes = 0

    def put(bytes_):
        nonlocal writes
        base = _line_base(site["address"])
        if not _guard_ok(image, site):
            return "stale"
        off = base - BASE
        line = bytearray(image[off:off + LINE])
        line[site["line_off"]:site["line_off"] + site["len"]] = bytes_
        writes += 1
        if fail_write:
            return "writefail"
        if not drop_write:
            image[off:off + LINE] = line
        return "ok"

    if not _guard_ok(image, site):
        return "refused", 0
    if _state(image, site) not in (have, want):
        return "refused", 0
    if _state(image, site) == want:
        return "nothing", 0
    touched = False
    r = put(site["changed"] if not direction else site["stock"])
    if r == "stale":
        return "refused", 0
    touched = True
    if r != "ok" or _state(image, site) != want:
        if _state(image, site) == have:
            ok = True
        else:
            ok = put(site["stock"] if not direction else site["changed"]) == "ok" and _state(image, site) == have
        return ("undone" if ok else "undo_incomplete"), writes
    return "done", writes


class DefinitionTests(unittest.TestCase):
    def test_design_and_header_agree(self):
        d = json.loads(DESIGN.read_text(encoding="utf8"))
        h = parse_header(HEADER.read_text(encoding="utf8"))
        s = h["site"]
        self.assertEqual(h["design"], d["design"])
        self.assertEqual(h["image_sha256"], d["artifact_sha256"])
        self.assertEqual(h["patched_sha256"], d["evidence"]["patched_sha256"])
        self.assertEqual(h["base"], BASE)
        self.assertEqual(h["line_len"], LINE)
        self.assertEqual(s["address"], int(d["patch"]["virtual_address"], 16))
        self.assertEqual(s["len"], len(bytes.fromhex(d["patch"]["old"])))
        self.assertEqual(s["stock"], bytes.fromhex(d["patch"]["old"]))
        self.assertEqual(s["changed"], bytes.fromhex(d["patch"]["new"]))
        self.assertEqual(s["address"] & (LINE - 1), s["line_off"])
        self.assertLessEqual(s["line_off"] + s["len"], LINE)
        self.assertEqual(len(s["line"]), LINE)


@unittest.skipUnless(HAVE_IMAGE, "pinned cpapp-b.bin is not available")
class PinnedImageTests(unittest.TestCase):
    def setUp(self):
        self.image = IMAGE.read_bytes()
        self.site = parse_header(HEADER.read_text(encoding="utf8"))["site"]

    def test_header_line_matches_the_image(self):
        base = _line_base(self.site["address"]) - BASE
        self.assertEqual(self.image[base:base + LINE], self.site["line"])
        self.assertEqual(self.image[self.site["address"] - BASE:][:self.site["len"]], self.site["stock"])

    def test_apply_changes_only_the_two_bytes_and_reaches_the_pinned_digest(self):
        mem = bytearray(self.image)
        verdict, writes = run(mem, self.site)
        self.assertEqual((verdict, writes), ("done", 1))
        changed = [i for i, (a, b) in enumerate(zip(self.image, mem)) if a != b]
        self.assertEqual(changed, [self.site["address"] - BASE, self.site["address"] - BASE + 1])
        self.assertEqual(hashlib.sha256(mem).hexdigest(),
                         json.loads(DESIGN.read_text(encoding="utf8"))["evidence"]["patched_sha256"])

    def test_apply_again_and_undo_on_stock_write_nothing(self):
        mem = bytearray(self.image)
        run(mem, self.site)
        self.assertEqual(run(mem, self.site), ("nothing", 0))
        stock = bytearray(self.image)
        self.assertEqual(run(stock, self.site, direction=1), ("nothing", 0))
        self.assertEqual(stock, self.image)

    def test_undo_restores_the_image_byte_for_byte(self):
        mem = bytearray(self.image)
        self.assertEqual(run(mem, self.site)[0], "done")
        self.assertEqual(run(mem, self.site, direction=1), ("done", 1))
        self.assertEqual(mem, self.image)

    def test_guard_drift_and_a_foreign_site_are_refused(self):
        mem = bytearray(self.image)
        base = _line_base(self.site["address"]) - BASE
        mem[base + 10] ^= 0xFF
        self.assertEqual(run(mem, self.site), ("refused", 0))
        mem = bytearray(self.image)
        mem[self.site["address"] - BASE] = 0xAA
        self.assertEqual(run(mem, self.site), ("refused", 0))

    def test_a_lost_write_is_caught_and_undone(self):
        mem = bytearray(self.image)
        self.assertEqual(run(mem, self.site, drop_write=True)[0], "undone")
        self.assertEqual(mem, self.image)

    def test_a_failed_write_is_undone(self):
        mem = bytearray(self.image)
        self.assertEqual(run(mem, self.site, fail_write=True)[0], "undone")
        self.assertEqual(mem, self.image)


@unittest.skipUnless(HAVE_IMAGE, "pinned cpapp-b.bin is not available")
class GeneratorTests(unittest.TestCase):
    def setUp(self):
        self.gen = load_generator()
        self.image = IMAGE.read_bytes()

    def test_generator_accepts_the_pinned_image(self):
        d, line_addr, line_off, old, new, line, digest, patched = self.gen.build(DESIGN, self.image)
        self.assertEqual(digest, d["artifact_sha256"])
        self.assertEqual(patched, d["evidence"]["patched_sha256"])
        self.assertEqual((old, new), (b"\x09\x78", b"\x0f\x21"))

    def test_generator_refuses_a_wrong_image(self):
        bad = bytearray(self.image)
        bad[0] ^= 0xFF
        with self.assertRaises(SystemExit):
            self.gen.build(DESIGN, bytes(bad))

    def test_generator_refuses_a_site_that_crosses_a_line(self):
        d = json.loads(DESIGN.read_text(encoding="utf8"))
        va = 0x4A037F                             # last byte of the line: a two-byte site would cross it
        off = va - BASE
        old = self.image[off:off + 2]
        d["patch"]["virtual_address"] = hex(va)
        d["patch"]["file_offset"] = hex(off)
        d["patch"]["old"] = old.hex()
        d["patch"]["new"] = bytes(b ^ 0xFF for b in old).hex()
        d["evidence"].pop("patched_sha256", None)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "burst15_crossing.json"
            path.write_text(json.dumps(d), encoding="utf8")
            with self.assertRaises(SystemExit):
                self.gen.build(path, self.image)

    def test_generator_refuses_a_wrong_pinned_patched_digest(self):
        d = json.loads(DESIGN.read_text(encoding="utf8"))
        d["evidence"]["patched_sha256"] = "0" * 64
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "burst15_badpatch.json"
            path.write_text(json.dumps(d), encoding="utf8")
            with self.assertRaises(SystemExit):
                self.gen.build(path, self.image)


class BuiltLibraryTests(unittest.TestCase):
    """The built libraries must match the pins the runner checks before sending them."""

    PIN_SOURCE = TOOLS / "c2_level_run.py"
    HARNESS = TOOLS / "helper_c2" / "emu_code_write.py"
    LEVELS = (32, 33, 34)

    def pins(self):
        text = self.PIN_SOURCE.read_text(encoding="utf8")
        found = {(int(a), b): h for a, b, h in
                 re.findall(r"\((\d+), \"([^\"]+)\"\): \"([0-9a-f]{64})\"", text)}
        return {level: found.get((level, "burst15_c2_v1")) for level in self.LEVELS}

    def test_both_levels_are_pinned(self):
        pins = self.pins()
        for level in self.LEVELS:
            self.assertIsNotNone(pins[level], "level %d has no pin" % level)

    def test_pinned_files_match_their_hash(self):
        for level, sha in self.pins().items():
            path = TOOLS / "helper_c2" / ("libJit_c2_level%d_burst15_c2_v1.so" % level)
            self.assertTrue(path.is_file(), "%s is missing" % path.name)
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), sha,
                             "%s does not match its pin" % path.name)

    def test_the_emulator_harness_is_present(self):
        self.assertTrue(self.HARNESS.is_file())


class ReadOnlyBuildTests(unittest.TestCase):
    """Level 34 must have no write path in the ELF, not merely a runtime refusal."""

    CHECKER = TOOLS / "helper_c2" / "check_no_cp_write.py"
    LIB = TOOLS / "helper_c2" / "libJit_c2_level34_burst15_c2_v1.so"

    def test_the_checker_is_present(self):
        self.assertTrue(self.CHECKER.is_file())

    def test_level_34_has_no_cp_write_call(self):
        try:
            import capstone  # noqa: F401
            import elftools  # noqa: F401
        except ImportError:
            if os.environ.get("BURST15_STRICT_ELF_CHECK") == "1":
                self.fail("capstone and pyelftools are required for the release safety check")
            self.skipTest("capstone and pyelftools are not installed (set BURST15_STRICT_ELF_CHECK=1 to fail instead)")
        if not self.LIB.is_file():
            self.skipTest("the level 34 library is not present")
        import importlib.util
        spec = importlib.util.spec_from_file_location("check_no_cp_write", self.CHECKER)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        sites, indirect = module.call_sites(self.LIB)
        self.assertEqual(indirect, [], "level 34 has an indirect branch outside .plt")
        self.assertEqual(len(sites), 1, "level 34 has more than one sen_dma_transfer call")
        values = {v for _, v in sites}
        self.assertEqual(values, {0}, "level 34 asks for a CP write: %r" % sorted(values))


if __name__ == "__main__":
    unittest.main()
