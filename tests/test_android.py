"""Actual CLI cases for the explicit simple-Android-XML contract."""

import codecs
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
from xml.sax.saxutils import escape

from l10n_doctor.android import load_android_catalog


REPO = Path(__file__).resolve().parents[1]
EMPTY = b"<resources/>"


def xml_catalog(mapping):
    return ("<?xml version='1.0' encoding='UTF-8'?>\n<resources>\n" + "".join(
        '<string name="' + key + '">' + escape(value) + "</string>\n"
        for key, value in mapping.items()
    ) + "</resources>\n").encode("utf-8")


class AndroidContractTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="l10n Android [fixture] & ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.base = self.root / "base strings.xml"
        self.target = self.root / "target (ko).xml"
        self.base.write_bytes(EMPTY)
        self.target.write_bytes(EMPTY)

    def cli(self, mode="none", output="json", resource_format="android",
            base=None, target=None):
        return subprocess.run([
            sys.executable, "-B", "-m", "l10n_doctor", "check",
            "--format", resource_format, "--base", str(self.base if base is None else base),
            "--target", str(self.target if target is None else target),
            "--placeholders", mode, "--output", output,
        ], cwd=REPO, capture_output=True, timeout=20)

    def snapshot(self):
        return sorted((p.name, p.read_bytes(), p.stat().st_mtime_ns)
                      for p in self.root.iterdir() if p.is_file())

    def report(self, actual, expected_code):
        self.assertEqual(actual.returncode, expected_code, actual.stderr)
        self.assertEqual(actual.stderr, b"")
        parsed = json.loads(actual.stdout)
        self.assertEqual(set(parsed), {"schema_version", "status", "base_keys", "target_keys", "findings"})
        self.assertEqual(parsed["schema_version"], 1)
        self.assertEqual(parsed["status"], "clean" if expected_code == 0 else "findings")
        return parsed

    def invalid(self, actual, role):
        self.assertEqual(actual.returncode, 2, actual.stderr + actual.stdout)
        self.assertEqual(actual.stdout, b"")
        self.assertIn(f"error: {role} catalog:".encode(), actual.stderr)
        self.assertNotIn(b"Traceback", actual.stderr)
        self.assertNotIn(b"CATALOG_PRIVATE_SENTINEL", actual.stderr)

    def test_xml_decoding_and_simple_empty_strings(self):
        self.base.write_bytes(
            b"<?xml version='1.0' encoding='UTF-8'?>\r\n"
            b"<!--document-->\r\n<resources>\r\n"
            b' <string name="A_1">A &amp; B &lt; C &gt; D &#xAC00; &#128640;\r\nline</string>\r\n'
            b' <string name="empty"/>\r\n<!--catalog note--></resources>\r\n<!--end-->'
        )
        self.target.write_bytes(xml_catalog({"A_1": "번역", "empty": ""}))
        # Check the parser's exact XML-normalized character data as well as its
        # public comparison entrypoint; no AAPT post-processing is claimed.
        self.assertEqual(load_android_catalog(self.base), {
            "A_1": "A & B < C > D 가 🚀\nline", "empty": "",
        })
        before = self.snapshot()
        self.assertEqual(self.report(self.cli(), 0)["findings"], [])
        self.assertEqual(self.snapshot(), before)

    def test_empty_catalog_and_exact_case(self):
        self.report(self.cli(), 0)
        self.base.write_bytes(xml_catalog({"lower": "", "Upper": "A"}))
        self.target.write_bytes(xml_catalog({"lower": " ", "upper": "B"}))
        report = self.report(self.cli(), 1)
        self.assertEqual([(f["key"], f["code"]) for f in report["findings"]], [
            ("Upper", "missing_key"), ("upper", "extra_key"),
        ])

    def test_missing_extra_blank_and_placeholders_default_opt_in(self):
        self.base.write_bytes(xml_catalog({
            "missing": "CATALOG_PRIVATE_SENTINEL base",
            "blank": "Go",
            "welcome": "%1$s %2$d",
            "both_blank": "",
        }))
        self.target.write_bytes(xml_catalog({
            "extra": "CATALOG_PRIVATE_SENTINEL target",
            "blank": " \t\u2003",
            "welcome": "%1$s %2$s",
            "both_blank": " ",
        }))
        before = self.snapshot()
        default = self.report(self.cli(), 1)
        self.assertEqual([(f["key"], f["code"]) for f in default["findings"]], [
            ("blank", "empty_translation"), ("extra", "extra_key"), ("missing", "missing_key"),
        ])
        result = self.cli("printf")
        parsed = self.report(result, 1)
        self.assertEqual([(f["key"], f["code"]) for f in parsed["findings"]], [
            ("blank", "empty_translation"), ("extra", "extra_key"), ("missing", "missing_key"),
            ("welcome", "placeholder_mismatch"),
        ])
        self.assertEqual(parsed["findings"][-1]["base_placeholders"], ["%1$s", "%2$d"])
        self.assertEqual(parsed["findings"][-1]["target_placeholders"], ["%1$s", "%2$s"])
        self.assertNotIn(b"CATALOG_PRIVATE_SENTINEL", result.stdout + result.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_xml_character_reference_placeholders_and_supported_reorder(self):
        self.base.write_bytes(
            b'<resources><string name="greet">&#37;1$s &#37;2$d</string>'
            b'<string name="custom">&#123;player&#125;</string></resources>'
        )
        self.target.write_bytes(xml_catalog({"greet": "%2$d %1$s", "custom": "{player}"}))
        self.report(self.cli("printf"), 0)
        self.report(self.cli("named"), 0)
        self.target.write_bytes(xml_catalog({"greet": "%2$s %1$s", "custom": "player"}))
        self.assertEqual(self.report(self.cli("printf"), 1)["findings"][0]["key"], "greet")
        self.assertEqual(self.report(self.cli("named"), 1)["findings"][0]["key"], "custom")

    def test_android_default_text_and_placeholder_opt_out(self):
        self.base.write_bytes(xml_catalog({"greet": "%1$s"}))
        self.target.write_bytes(xml_catalog({"greet": "%1$d"}))
        actual = subprocess.run([
            sys.executable, "-B", "-m", "l10n_doctor", "check", "--format", "android",
            "--base", str(self.base), "--target", str(self.target),
        ], cwd=REPO, capture_output=True, timeout=20)
        self.assertEqual(actual.returncode, 0, actual.stderr)
        self.assertEqual(actual.stderr, b"")
        self.assertEqual(actual.stdout.splitlines(), [
            b"Toris L10n Doctor: clean", b"Base keys: 1 | Target keys: 1 | Findings: 0",
        ])

    def test_unsupported_placeholder_dialect_remains_policy_skip(self):
        # The XML structure is supported, while the selected formatting
        # dialect is not. Preserve the pre-existing conservative policy.
        self.base.write_bytes(xml_catalog({"format": "%03d", "named": "{count, plural, one {x} other {y}}"}))
        self.target.write_bytes(xml_catalog({"format": "%s", "named": "{player}"}))
        self.report(self.cli("printf"), 0)
        self.report(self.cli("named"), 0)

    def test_invalid_documents_and_unsupported_constructs_atomic(self):
        cases = {
            "empty": b"",
            "malformed": b"<resources><string name='a'>broken</resources>",
            "not XML": b'{"a":"b"}',
            "invalid UTF-8": b"<resources>\xff</resources>",
            "BOM": b"\xef\xbb\xbf<resources/>",
            "embedded null": b"<resources>\x00</resources>",
            "XML 1.1": b"<?xml version='1.1'?><resources/>",
            "non UTF-8 declaration": b"<?xml version='1.0' encoding='ISO-8859-1'?><resources/>",
            "wrong root": b"<strings/>",
            "multiple roots": b"<resources/><resources/>",
            "root attribute": b'<resources sample="a"/>',
            "root namespace declaration": b'<resources xmlns="urn:fixture"/>',
            "unused namespace": b'<resources xmlns:x="urn:fixture"/>',
            "string namespace declaration": b'<resources><string xmlns:x="urn:fixture" name="a">text</string></resources>',
            "namespace prefix": b'<resources><x:string name="a"/></resources>',
            "root text": b"<resources>CATALOG_PRIVATE_SENTINEL<string name='a'/></resources>",
            "root tail": b"<resources><string name='a'/>CATALOG_PRIVATE_SENTINEL</resources>",
            "processing instruction": b"<?work CATALOG_PRIVATE_SENTINEL?><resources/>",
            "processing instruction in resource": b"<resources><?work fixture?><string name='a'/></resources>",
            "comment in string": b"<resources><string name='a'>before<!-- note -->after</string></resources>",
            "CDATA": b"<resources><string name='a'><![CDATA[plain]]></string></resources>",
            "nested styled text": b"<resources><string name='a'>prefix<b>bold</b>suffix</string></resources>",
            "nested string": b"<resources><string name='a'><string name='b'/></string></resources>",
            "array": b"<resources><string name='known'/><string-array name='a'><item>x</item></string-array></resources>",
            "plural": b"<resources><string name='known'/><plurals name='a'><item quantity='one'>x</item></plurals></resources>",
            "unrelated item": b"<resources><color name='a'>#fff</color></resources>",
            "missing name": b"<resources><string/></resources>",
            "empty name": b"<resources><string name=''/></resources>",
            "bad name character": b"<resources><string name='a-b'/></resources>",
            "non ASCII name": "<resources><string name='이름'/></resources>".encode(),
            "numeric name start": b"<resources><string name='1x'/></resources>",
            "overlong name": b"<resources><string name='" + b"a" * 257 + b"'/></resources>",
            "duplicate key": b"<resources><string name='same'/><string name='same'/></resources>",
            "duplicate attribute": b"<resources><string name='a' name='b'/></resources>",
            "translatable attribute": b"<resources><string name='a' translatable='false'/></resources>",
            "formatted attribute": b"<resources><string name='a' formatted='false'/></resources>",
            "other attribute": b"<resources><string name='a' product='mobile'/></resources>",
            "alias": b"<resources><string name='a'> @string/other </string></resources>",
            "attribute reference": b"<resources><string name='a'>?attr/my_name</string></resources>",
            "character escaped alias": b"<resources><string name='a'>&#64;string/other</string></resources>",
            "Android escape": b"<resources><string name='a'>\\n</string></resources>",
            "escaped unicode": b"<resources><string name='a'>\\u0025s</string></resources>",
            "quoted region": b"<resources><string name='a'>&quot;quoted&quot;</string></resources>",
            "single apostrophe": b"<resources><string name='a'>don&apos;t</string></resources>",
            "apostrophe literal": b"<resources><string name='a'>that's not supported</string></resources>",
            "unknown XML entity": b"<resources><string name='a'>&unknown;</string></resources>",
            "DOCTYPE": b"<!DOCTYPE resources><resources/>",
            "internal declaration": b"<!DOCTYPE resources [<!ENTITY sample 'CATALOG_PRIVATE_SENTINEL'>]><resources><string name='a'>&sample;</string></resources>",
            "external subset": b"<!DOCTYPE resources SYSTEM 'not-opened-fixture.dtd'><resources/>",
            "external declaration": b"<!DOCTYPE resources [<!ENTITY sample SYSTEM 'not-opened-fixture.txt'>]><resources><string name='a'>&sample;</string></resources>",
        }
        for name, invalid in cases.items():
            for role, path in (("base", self.base), ("target", self.target)):
                with self.subTest(case=name, role=role):
                    self.base.write_bytes(EMPTY)
                    self.target.write_bytes(EMPTY)
                    path.write_bytes(invalid)
                    before = self.snapshot()
                    for output in ("json", "text"):
                        self.invalid(self.cli(output=output), role)
                    self.assertEqual(self.snapshot(), before)

    def test_non_utf8_xml_encodings_with_and_without_bom_refused(self):
        # ASCII-only UTF-16/32 can be byte-valid UTF-8 if NULs are ignored.
        # Expat may otherwise autodetect its encoding even with an explicit
        # UTF-8 parser override. Exercise both roles and both output modes.
        encodings = [
            ("utf-16-le", codecs.BOM_UTF16_LE, "UTF-16"),
            ("utf-16-be", codecs.BOM_UTF16_BE, "UTF-16"),
            ("utf-32-le", codecs.BOM_UTF32_LE, "UTF-32"),
            ("utf-32-be", codecs.BOM_UTF32_BE, "UTF-32"),
        ]
        for encoding, bom, declared in encodings:
            docs = [
                # Independently reported original blocker fixture, exactly.
                "<resources><string name='a'>base</string></resources>",
                "<?xml version='1.0' encoding='UTF-8'?><resources/>",
                f"<?xml version='1.0' encoding='{declared}'?><resources/>",
            ]
            for doc_index, doc in enumerate(docs):
                for with_bom in (False, True):
                    raw = (bom if with_bom else b"") + doc.encode(encoding)
                    for role, path in (("base", self.base), ("target", self.target)):
                        with self.subTest(encoding=encoding, doc=doc_index,
                                          bom=with_bom, role=role):
                            valid_other = b"<resources><string name='b'>target</string></resources>"
                            self.base.write_bytes(valid_other)
                            self.target.write_bytes(valid_other)
                            path.write_bytes(raw)
                            before = self.snapshot()
                            for output in ("json", "text"):
                                actual = self.cli(output=output)
                                self.invalid(actual, role)
                                if not with_bom:
                                    self.assertIn(b"UTF-8 XML without NUL bytes", actual.stderr)
                            self.assertEqual(self.snapshot(), before)

    def test_nul_is_invalid_literally_and_as_numeric_reference(self):
        invalid_docs = [
            b"\x00<resources/>",
            b"<resources><string name='a'>prefix\x00suffix</string></resources>",
            b"<resources/>\x00",
            b"<resources><string name='a'>&#0;</string></resources>",
            b"<resources><string name='a'>&#x0;</string></resources>",
            b"<resources><string name='a'>&#x0000;</string></resources>",
        ]
        for raw in invalid_docs:
            for role, path in (("base", self.base), ("target", self.target)):
                with self.subTest(raw=raw, role=role):
                    self.base.write_bytes(EMPTY)
                    self.target.write_bytes(EMPTY)
                    path.write_bytes(raw)
                    before = self.snapshot()
                    for output in ("json", "text"):
                        self.invalid(self.cli(output=output), role)
                    self.assertEqual(self.snapshot(), before)

    def test_utf8_declaration_and_valid_xml_character_references(self):
        # Real valid UTF-8 with and without a declaration stays accepted;
        # XML tab/newline/carriage-return references are not NUL.
        entries = "<resources><string name='a'>한국어 🚀&#x9;&#10;&#13;</string></resources>"
        self.base.write_bytes(("<?xml version='1.0' encoding='UTF-8'?>" + entries).encode("utf-8"))
        self.target.write_bytes(entries.encode("utf-8"))
        before = self.snapshot()
        self.assertEqual(load_android_catalog(self.base), {"a": "한국어 🚀\t\n\r"})
        self.report(self.cli(), 0)
        self.assertEqual(self.snapshot(), before)

    def test_dtd_rejected_before_declared_entity_resolution(self):
        sentinel = self.root / "not-opened-fixture.txt"
        sentinel.write_bytes(b"CATALOG_PRIVATE_SENTINEL")
        self.base.write_bytes(
            b"<!DOCTYPE resources [<!ENTITY sample SYSTEM 'not-opened-fixture.txt'>]>"
            b"<resources><string name='entry'>&sample;</string></resources>"
        )
        before = self.snapshot()
        actual = self.cli()
        self.invalid(actual, "base")
        self.assertIn(b"must not contain a DTD or declared entities", actual.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_byte_and_name_boundaries(self):
        root = b"<resources/>"
        self.base.write_bytes(root + b" " * (4 * 1024 * 1024 - len(root)))
        self.report(self.cli(), 0)
        with self.base.open("ab") as stream:
            stream.write(b" ")
        self.invalid(self.cli(), "base")
        long_name = "a" * 256
        self.base.write_bytes(xml_catalog({long_name: "supported"}))
        self.target.write_bytes(xml_catalog({long_name: "지원"}))
        self.report(self.cli(), 0)

    def test_missing_directory_and_explicit_file_kind(self):
        self.target.unlink()
        self.invalid(self.cli(), "target")
        self.target.mkdir()
        self.invalid(self.cli(), "target")
        self.assertTrue(self.target.is_dir())

    def test_regular_symlink_same_explicit_scope(self):
        link = self.root / "explicit symlink.xml"
        try:
            link.symlink_to(self.target)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        self.report(self.cli(target=link), 0)
        directory = self.root / "directory"
        directory.mkdir()
        directory_link = self.root / "directory link"
        try:
            directory_link.symlink_to(directory, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("directory symlinks unavailable")
        self.invalid(self.cli(target=directory_link), "target")

    def test_fifo_refused_without_blocking_when_supported(self):
        if not hasattr(os, "mkfifo"):
            self.skipTest("FIFO unavailable")
        fifo = self.root / "fifo"
        os.mkfifo(fifo)
        self.invalid(self.cli(target=fifo), "target")

    def test_cross_format_model_and_order_determinism(self):
        # Equivalent already-decoded maps yield byte-identical reports in both
        # resource formats. Independent key/blank model checks the core gate.
        rng = random.Random(12629)
        keys = [f"key_{index}" for index in range(14)]
        values = ["", " ", "\n\t", "한글 🚀", "A & B < C", "{player}", "{other}",
                  "%s %d", "%2$d %1$s", "%1$d", "100%%"]
        json_base = self.root / "base.json"
        json_target = self.root / "target.json"
        for i in range(16):
            base = {k: rng.choice(values) for k in keys if rng.random() < 0.8}
            target = {k: rng.choice(values) for k in keys if rng.random() < 0.8}
            self.base.write_bytes(xml_catalog(base))
            self.target.write_bytes(xml_catalog(target))
            json_base.write_text(json.dumps(base, ensure_ascii=False), encoding="utf-8")
            json_target.write_text(json.dumps(target, ensure_ascii=False), encoding="utf-8")
            snapshot = self.snapshot()
            expected = []
            for key in sorted(set(base) | set(target)):
                if key not in target:
                    expected.append((key, "missing_key"))
                elif key not in base:
                    expected.append((key, "extra_key"))
                elif base[key].strip() and not target[key].strip():
                    expected.append((key, "empty_translation"))
            for mode in ("none", "named", "printf"):
                with self.subTest(index=i, mode=mode):
                    for output in ("text", "json"):
                        android = self.cli(mode, output)
                        json_result = self.cli(mode, output, "json", json_base, json_target)
                        self.assertEqual(
                            (android.returncode, android.stdout, android.stderr),
                            (json_result.returncode, json_result.stdout, json_result.stderr),
                        )
                        if mode == "none" and output == "json":
                            report = self.report(android, int(bool(expected)))
                            self.assertEqual([(f["key"], f["code"]) for f in report["findings"]], expected)
                            self.assertEqual((report["base_keys"], report["target_keys"]), (len(base), len(target)))
            self.assertEqual(self.snapshot(), snapshot)
            first = self.cli("printf")
            self.base.write_bytes(xml_catalog(dict(reversed(list(base.items())))))
            self.target.write_bytes(xml_catalog(dict(reversed(list(target.items())))))
            reordered = self.cli("printf")
            self.assertEqual((first.returncode, first.stdout, first.stderr),
                             (reordered.returncode, reordered.stdout, reordered.stderr))


if __name__ == "__main__":
    unittest.main()
