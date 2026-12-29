"""Explicit mixed Android files: strict reader, typed findings and actual CLI."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from xml.sax.saxutils import escape

from l10n_doctor.android_plurals import MAX_GROUPS, MAX_STRINGS, load_mixed_catalog
from l10n_doctor.parser import CatalogError, MAX_INPUT_BYTES


REPO = Path(__file__).resolve().parents[1]
PRIVATE = (b"PRIVATE_PATH", b"PRIVATE_NAME", b"PRIVATE_VALUE", b"PRIVATE_ARGUMENT")


def document(strings, plurals, reverse=False):
    pieces = [f'<string name="{key}">{escape(value)}</string>'
              for key, value in strings.items()]
    pieces += [f'<plurals name="{key}">' + "".join(
        f'<item quantity="{q}">{escape(value)}</item>'
        for q, value in (reversed(list(items.items())) if reverse else items.items())
    ) + "</plurals>" for key, items in plurals.items()]
    if reverse:
        pieces.reverse()
    return ("<?xml version='1.0' encoding='UTF-8'?>\n<resources><!-- mixed -->" +
            "".join(pieces) + "</resources>\n").encode("utf-8")


class MixedReaderTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "PRIVATE_PATH.xml"

    def parse(self, raw):
        self.path.write_bytes(raw.encode("utf-8") if isinstance(raw, str) else raw)
        before = self.path.read_bytes(), self.path.stat().st_mtime_ns
        try:
            return load_mixed_catalog(self.path)
        finally:
            self.assertEqual((self.path.read_bytes(), self.path.stat().st_mtime_ns), before)

    def test_typed_lexical_names_and_decoding(self):
        raw = ('<?xml version="1.0" encoding="utf-8"?>\r\n<resources>'
               '<plurals name="same"><!-- x --><item quantity="other">A &amp; B</item>'
               '<item quantity="few">&#xAC00; &#128640;</item></plurals>'
               '<string name="same">a\r\nb</string><string name="SAME"/>'
               '<plurals name="SAME"><item quantity="other"/></plurals></resources>')
        self.assertEqual(self.parse(raw), ({"same": "a\nb", "SAME": ""},
                         {"same": {"other": "A & B", "few": "가 🚀"}, "SAME": {"other": ""}}))
        self.assertEqual(self.parse("<resources/>"), ({}, {}))
        self.assertEqual(self.parse(document({"solo": "한글"}, {})), ({"solo": "한글"}, {}))
        self.assertEqual(self.parse(document({}, {"solo": {"other": "한글"}})), ({}, {"solo": {"other": "한글"}}))

    def test_late_unsupported_or_duplicate_resource_refuses_whole_file(self):
        valid = ('<resources><string name="PRIVATE_NAME">PRIVATE_VALUE</string>'
                 '<plurals name="PRIVATE_NAME"><item quantity="other">PRIVATE_VALUE</item></plurals>')
        invalid = [
            '<string name="PRIVATE_NAME">duplicate</string>',
            '<string name="PRIVATE_NAM&#69;">duplicate</string>',
            '<plurals name="PRIVATE_NAME"><item quantity="other">duplicate</item></plurals>',
            '<plurals name="new"><item quantity="other">a</item><item quantity="oth&#101;r">b</item></plurals>',
            '<plurals name="new"/>',
            '<string-array name="new"><item>PRIVATE_VALUE</item></string-array>',
            '<integer name="new">4</integer>', '<item name="new" type="string">x</item>',
            '<string name="new" translatable="false">PRIVATE_VALUE</string>',
            '<string name="new"><b>PRIVATE_VALUE</b></string>',
            '<string name="new">x<!-- not plain data -->y</string>',
            '<string name="new">x<![CDATA[PRIVATE_VALUE]]></string>',
            '<string name="new"> @string/PRIVATE_NAME</string>',
            '<string name="new">&#63;attr/PRIVATE_NAME</string>',
            '<string name="new">&#x5c;n</string>',
            '<string name="new">&quot;PRIVATE_VALUE&quot;</string>',
            '<string name="new">&apos;</string>',
            '<string name="한글">PRIVATE_VALUE</string>',
            '<string name="n' + 'x'*256 + '">PRIVATE_VALUE</string>',
            '<plurals name="new" formatted="false"><item quantity="other">x</item></plurals>',
            '<plurals name="new">PRIVATE_VALUE<item quantity="other">x</item></plurals>',
            '<plurals name="new"><item quantity="OTHER">x</item></plurals>',
            '<plurals name="new"><item quantity="other">x<!-- hidden -->y</item></plurals>',
            '<plurals name="new"><item quantity="other"><string name="x">x</string></item></plurals>',
            '<plurals name="new"><item quantity="other">&#64;string/PRIVATE_NAME</item></plurals>',
            '<plurals name="new"><item quantity="other">PRIVATE_VALUE&#x5c;n</item></plurals>',
            '<plurals name="new"><item quantity="other"/><string name="x">x</string></plurals>',
            '<string name="new"><plurals name="x"><item quantity="other">x</item></plurals></string>',
            '<string xmlns:x="urn:PRIVATE_VALUE" name="new">x</string>',
            '<?private PRIVATE_VALUE?>', 'PRIVATE_VALUE', '<',
        ]
        for element in invalid:
            with self.subTest(element=element[:70]), self.assertRaises(CatalogError) as caught:
                self.parse(valid + element + "</resources>")
            for token in PRIVATE:
                self.assertNotIn(token.decode("ascii"), str(caught.exception))

    def test_strict_encoding_and_xml_declarations(self):
        controls = [
            b"", b"<other/>", b"<resources PRIVATE_NAME='x'/>", b"<resources/><resources/>",
            b"\xef\xbb\xbf<resources/>", b"<resources>\xff</resources>",
            "<resources/>".encode("utf-16-le"), "<resources/>".encode("utf-32-be"),
            b"<?xml version='1.1'?><resources/>",
            b"<?xml version='1.0' encoding='UTF-16'?><resources/>",
            b"<!DOCTYPE resources SYSTEM 'file:///PRIVATE_PATH'><resources/>",
            b"<!DOCTYPE resources [<!ENTITY p 'PRIVATE_VALUE'>]><resources><string name='x'>&p;</string></resources>",
            b"<resources xmlns='urn:PRIVATE_VALUE'/>",
        ]
        for raw in controls:
            with self.subTest(raw=raw[:60]), self.assertRaises(CatalogError):
                self.parse(raw)

    def test_bound_and_per_type_resource_counts(self):
        raw = document({"same": "x"}, {"same": {"other": "x"}})
        self.assertEqual(self.parse(raw + b" " * (MAX_INPUT_BYTES - len(raw))),
                         ({"same": "x"}, {"same": {"other": "x"}}))
        with self.assertRaisesRegex(CatalogError, "4 MiB"):
            self.parse(raw + b" " * (MAX_INPUT_BYTES - len(raw) + 1))
        strings = {f"n{i}": "x" for i in range(MAX_STRINGS)}
        groups = {f"n{i}": {"other": "x"} for i in range(MAX_GROUPS)}
        raw = document(strings, groups)
        self.assertLess(len(raw), MAX_INPUT_BYTES)
        self.assertEqual(self.parse(raw), (strings, groups))
        with self.assertRaisesRegex(CatalogError, "20000 string limit"):
            self.parse(document({**strings, "extra": "x"}, {}))
        with self.assertRaisesRegex(CatalogError, "20000 group limit"):
            self.parse(document({}, {**groups, "extra": {"other": "x"}}))


class MixedCLIContract(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="l10n mixed ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.base = self.root / "PRIVATE_PATH base.xml"
        self.target = self.root / "PRIVATE_PATH target.xml"
        self.unused = self.root / "PRIVATE_PATH unused.xml"
        self.unused.write_bytes(b"PRIVATE_VALUE invalid")
        self.write(({}, {}), ({}, {}))

    def write(self, base, target, reverse=False):
        self.base.write_bytes(document(*base, reverse=reverse))
        self.target.write_bytes(document(*target, reverse=reverse))

    def snapshot(self):
        return {p.name: (p.read_bytes(), p.stat().st_mtime_ns, p.stat().st_mode)
                for p in self.root.iterdir() if p.is_file() and not p.is_symlink()}

    def run_raw(self, args, stdout=subprocess.PIPE):
        before = self.snapshot()
        p = subprocess.run([sys.executable, "-B", "-m", "l10n_doctor", *map(str, args)],
                           cwd=REPO, stdout=stdout, stderr=subprocess.PIPE, timeout=30)
        self.assertEqual(self.snapshot(), before)
        return p

    def args(self, *extra, base=None, target=None):
        return ["check-android-mixed", "--base", self.base if base is None else base,
                "--target", self.target if target is None else target, *extra]

    def json(self, *flags, status=0):
        result = self.run_raw(self.args("--output", "json", *flags))
        self.assertEqual((result.returncode, result.stderr), (status, b""), result.stderr)
        r = json.loads(result.stdout)
        self.assertEqual(r["android_mixed_schema_version"], 1)
        self.assertEqual(r["status"], "clean" if status == 0 else "findings")
        self.assertEqual(r["finding_records"], sum(r[section]["finding_records"] for section in ("strings", "plurals")))
        for section in ("strings", "plurals"):
            self.assertEqual(r[section]["finding_records"], sum(r[section]["finding_counts"].values()))
            self.assertNotIn("findings", r[section])
        for token in PRIVATE:
            if token != b"PRIVATE_NAME" or "--details" not in flags:
                self.assertNotIn(token, result.stdout)
        if "--details" in flags:
            self.assertEqual(len(r["findings"]), r["finding_records"])
            for row in r["findings"]:
                self.assertEqual(set(row), {"resource_type", "name", "quantity", "code"})
        else:
            self.assertNotIn("findings", r)
        return r

    def refused(self, args):
        p = self.run_raw(args)
        self.assertEqual(p.returncode, 2, p.stderr+p.stdout)
        self.assertEqual(p.stdout, b"")
        self.assertTrue(p.stderr)
        for token in PRIVATE + (b"Traceback",):
            self.assertNotIn(token, p.stderr)
        return p

    def test_typed_findings_count_and_local_policy_without_category_parity(self):
        base = ({"PRIVATE_NAME": "%d PRIVATE_VALUE", "blank": "ok", "moved": "ok", "same_blank": ""},
                {"PRIVATE_NAME": {"one": "%d", "other": "%d"},
                 "b_only": {"other": "ok"}, "shared": {"other": " "}})
        target = ({"PRIVATE_NAME": "%s PRIVATE_VALUE", "blank": "", "b_only": "ok", "same_blank": ""},
                  {"PRIVATE_NAME": {"few": "%s", "other": "%s"},
                   "moved": {"one": "ok"}, "shared": {"other": "ok"}})
        self.write(base, target)
        args = ("--base-require", "one", "--placeholders", "printf")
        detailed = self.json(*args, "--details", status=1)
        expected = [
            ("string", "PRIVATE_NAME", None, "placeholder_mismatch"),
            ("string", "b_only", None, "extra_key"),
            ("string", "blank", None, "empty_translation"),
            ("string", "moved", None, "missing_key"),
            ("plurals", "PRIVATE_NAME", "other", "placeholder_mismatch"),
            ("plurals", "b_only", None, "missing_group"),
            ("plurals", "b_only", "one", "missing_required_base_quantity"),
            ("plurals", "moved", None, "extra_group"),
            ("plurals", "moved", "other", "missing_required_target_quantity"),
            ("plurals", "shared", "one", "missing_required_base_quantity"),
            ("plurals", "shared", "other", "blank_base_item"),
        ]
        self.assertEqual([(f["resource_type"], f["name"], f["quantity"], f["code"])
                          for f in detailed["findings"]], expected)
        self.assertEqual(detailed["strings"]["placeholder_coverage"], {
            "shared_keys": 3, "checked": 2, "skipped_unsupported": 0,
            "skipped_empty_translation": 1, "not_checked_disabled": 0})
        self.assertEqual(detailed["plurals"]["placeholder_coverage"], {
            "shared_items": 2, "checked": 1, "skipped_unsupported": 0,
            "skipped_blank": 1, "not_checked_disabled": 0})
        self.assertEqual(detailed["plurals"]["base_only_items"], 2)
        self.assertEqual(detailed["plurals"]["target_only_items"], 2)
        detailed.pop("findings")
        self.assertEqual(self.json(*args, status=1), detailed)

    def test_exact_split_existing_modes_and_new_report_determinism(self):
        base = ({"PRIVATE_NAME": "%d", "x": "%f", "y": "ok"},
                {"PRIVATE_NAME": {"one": "%d", "other": "%d"}, "y": {"other": "%f"}})
        target = ({"PRIVATE_NAME": "%s", "x": "%f", "y": ""},
                  {"PRIVATE_NAME": {"other": "%s", "few": "ok"}, "y": {"other": "%f"}})
        self.write(base, target)
        opts = ("--base-require", "one", "--placeholders", "printf")
        result = self.run_raw(self.args(*opts, "--output", "json", "--details"))
        self.assertEqual(result.returncode, 1)
        mixed = json.loads(result.stdout)
        for i, (name, command) in enumerate((("strings", ["check", "--format", "android"]),
                                             ("plurals", ["check-plurals"]))):
            base_path, target_path = self.root / f"PRIVATE_PATH {name} base.xml", self.root / f"PRIVATE_PATH {name} target.xml"
            base_path.write_bytes(document(base[i], {}) if i == 0 else document({}, base[i]))
            target_path.write_bytes(document(target[i], {}) if i == 0 else document({}, target[i]))
            flags = ["--show-placeholder-coverage"] if i == 0 else ["--base-require", "one", "--details"]
            p = self.run_raw(command + ["--base", base_path, "--target", target_path,
                                       "--placeholders", "printf", "--output", "json", *flags])
            self.assertEqual((p.returncode, p.stderr), (1, b""))
            old = json.loads(p.stdout)
            if i == 0:
                counts = dict.fromkeys(mixed[name]["finding_counts"], 0)
                for row in old["findings"]:
                    counts[row["code"]] += 1
                self.assertEqual(mixed[name]["finding_counts"], counts)
                cv = old["placeholder_coverage"]
                self.assertEqual(mixed[name]["placeholder_coverage"], {
                    "shared_keys": cv["shared_keys"], "checked": len(cv["checked_keys"]),
                    "skipped_unsupported": len(cv["skipped_unsupported"]),
                    "skipped_empty_translation": len(cv["skipped_empty_translation_keys"]),
                    "not_checked_disabled": len(cv["not_checked_disabled_keys"])})
            else:
                old.pop("findings")
                self.assertEqual(mixed[name], old)
        self.write(base, target, reverse=True)
        p = self.run_raw(self.args(*opts, "--output", "json", "--details"))
        self.assertEqual((p.returncode, p.stdout, p.stderr), (result.returncode, result.stdout, result.stderr))
        text = self.run_raw(self.args(*opts))
        explicit = self.run_raw(self.args(*opts, "--output", "text"))
        self.assertEqual((text.returncode, text.stdout, text.stderr), (explicit.returncode, explicit.stdout, explicit.stderr))
        self.assertIn(b"Total finding records:", text.stdout)
        self.assertNotIn(b"PRIVATE_NAME", text.stdout)

    def test_clean_unequal_quantities_and_empty_or_homogeneous_pairs(self):
        self.write(({"PRIVATE_NAME": "x"}, {"PRIVATE_NAME": {"one": "%d", "other": "%d"}}),
                   ({"PRIVATE_NAME": "y"}, {"PRIVATE_NAME": {"other": "%d"}}))
        clean = self.json("--base-require", "one", "--placeholders", "printf")
        self.assertEqual(clean["finding_records"], 0)
        for pair in (({}, {}), ({"x": "x"}, {}), ({}, {"x": {"other": "%f"}})):
            self.write(pair, pair)
            self.assertEqual(self.json()["finding_records"], 0)

    def test_late_invalid_atomic_and_old_formats_still_strict(self):
        pair = ({"PRIVATE_NAME": "PRIVATE_VALUE"}, {"PRIVATE_NAME": {"other": "x"}})
        self.write(pair, pair)
        for args in (["check", "--format", "android", "--base", self.base, "--target", self.target],
                     ["check-plurals", "--base", self.base, "--target", self.target],
                     ["check-many", "--format", "android", "--base", self.base, "--target", "ko", self.target]):
            self.refused(args)
        for role in (self.base, self.target):
            self.write(pair, pair)
            role.write_bytes(document(*pair).replace(b"</resources>", b"<integer name='PRIVATE_NAME'>1</integer></resources>"))
            result = self.refused(self.args("--output", "json", "--details"))
            self.assertIn(b"base mixed catalog" if role == self.base else b"target mixed catalog", result.stderr)
        self.refused(self.args(target=self.root/"PRIVATE_PATH nonexistent.xml"))
        self.refused(self.args(target=self.root))

    def test_malformed_private_arguments_and_closed_stdout(self):
        args = self.args()
        for extra in (["--details", "--details"], ["--base", self.target],
                      ["--target", self.base], ["--base-require", "other", "--base-require", "other"],
                      ["--target-require", "PRIVATE_ARGUMENT"], ["--placeholders", "named"],
                      ["--output", "html"], ["--unknown", "PRIVATE_ARGUMENT"],
                      ["--output", "json", "--output", "text"]):
            self.refused(args + extra)
        self.refused(self.args(base=""))
        self.refused(self.args(target=""))
        for prefix in (["--unknown"], ["--unknown", "--"], ["-Q"]):
            self.refused(prefix + args)
        self.assertEqual(self.run_raw(["--", *args]).returncode, 0)
        self.assertIn(b"check-android-mixed", self.run_raw(["--help"]).stdout)
        fd_read, fd_write = os.pipe()
        os.close(fd_read)
        with os.fdopen(fd_write, "wb", buffering=0) as stream:
            p = self.run_raw(args, stdout=stream)
        self.assertEqual(p.returncode, 2)
        self.assertIn(b"unable to write report", p.stderr)

    def test_actual_one_bounded_stream_each_no_discovery_or_invalid_reads(self):
        pair = ({"PRIVATE_NAME": "%d PRIVATE_VALUE"}, {"PRIVATE_NAME": {"other": "%d"}})
        self.write(pair, pair)
        # Count returned streams and actual reads, not raw audit event count:
        # Python 3.9 may generate nested audit events for one Path.open.
        script = r"""
import json, os, runpy, sys
from pathlib import Path
watched=json.loads(sys.argv[1]); root=os.path.normcase(os.path.abspath(sys.argv[2]))
names={os.path.normcase(os.path.abspath(p)):label for label,p in watched.items()}
def key(p): return None if isinstance(p,int) else os.path.normcase(os.path.abspath(os.fsdecode(p)))
records=[]; audits=set(); unexpected=[]; active=None; original=Path.open
class Stream:
    def __init__(self, stream, label): self.s=stream; self.label=label
    def __getattr__(self, k): return getattr(self.s,k)
    def __enter__(self): self.s.__enter__(); return self
    def __exit__(self,*a):
        try: return self.s.__exit__(*a)
        finally: records.append([self.label,"close",self.s.closed])
    def read(self,*a,**kw):
        data=self.s.read(*a,**kw); records.append([self.label,"read",list(a),kw,len(data)]); return data
def opened(path,*a,**kw):
    global active
    label=names.get(key(path))
    if label is None: return original(path,*a,**kw)
    assert active is None; active=label
    try: s=original(path,*a,**kw)
    finally: active=None
    records.append([label,"stream"])
    return Stream(s,label)
def audit(event,args):
    if event not in ("open","os.listdir","os.scandir"): return
    if not args or not isinstance(args[0],(str,bytes,os.PathLike)): return
    path=key(args[0]); label=names.get(path)
    if event=="open" and label is not None:
        audits.add(label)
        if active!=label: unexpected.append("unwrapped")
    elif path==root or path.startswith(root+os.sep): unexpected.append(event)
Path.open=opened;sys.addaudithook(audit);sys.argv=["l10n_doctor"]+json.loads(sys.argv[3])
try: runpy.run_module("l10n_doctor",run_name="__main__")
except SystemExit:
    print("actual:"+json.dumps([records,sorted(audits),unexpected]),file=sys.stderr)
    raise
"""
        watched = {label: str(path) for label, path in (("base",self.base), ("target",self.target), ("unused",self.unused))}
        before = self.snapshot()
        args = list(map(str, self.args("--placeholders", "printf", "--output", "json")))
        for status, extra in ((0, []), (2, ["--details", "--details"])):
            p = subprocess.run([sys.executable, "-B", "-c", script, json.dumps(watched),
                                str(self.root), json.dumps(args+extra)],
                               cwd=REPO, capture_output=True, timeout=30)
            self.assertEqual(p.returncode, status, p.stderr)
            records, audits, unexpected = json.loads(p.stderr.decode().split("actual:")[1])
            expected = []
            if status == 0:
                for label, path in (("base",self.base), ("target",self.target)):
                    expected += [[label,"stream"], [label,"read",[MAX_INPUT_BYTES+1],{},path.stat().st_size],
                                 [label,"close",True]]
            self.assertEqual(records, expected)
            self.assertEqual(audits, ["base","target"] if status == 0 else [])
            self.assertEqual(unexpected, [])
            if status == 2:
                self.assertEqual(p.stdout, b"")
        self.assertEqual(self.snapshot(), before)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "FIFO unavailable")
    def test_fifo_refused_without_waiting(self):
        fifo = self.root / "PRIVATE_PATH fifo"
        os.mkfifo(fifo)
        self.assertIn(b"regular file", self.refused(self.args(target=fifo)).stderr)


if __name__ == "__main__":
    unittest.main()
