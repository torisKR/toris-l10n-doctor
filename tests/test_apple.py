"""Strict plain-text Apple catalog parsing and actual CLI acceptance."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from l10n_doctor.apple import load_apple_catalog
from l10n_doctor.parser import CatalogError, MAX_INPUT_BYTES

REPO = Path(__file__).resolve().parents[1]
PRIVATE = (b"PRIVATE_PATH", b"PRIVATE_KEY", b"PRIVATE_COPY", b"PRIVATE_LABEL")


def apple_catalog(mapping):
    def quote(value):
        value = (value.replace("\\", "\\\\").replace('"', '\\"')
                 .replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t"))
        return '"' + value + '"'
    return "".join(quote(k) + " = " + quote(v) + ";\n" for k, v in mapping.items()).encode("utf-8")


class AppleReaderTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="l10n-apple-reader-")
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "PRIVATE_PATH.strings"

    def parse(self, source):
        self.path.write_bytes(source.encode("utf-8") if isinstance(source, str) else source)
        before = (self.path.read_bytes(), self.path.stat().st_mtime_ns)
        try:
            return load_apple_catalog(self.path)
        finally:
            self.assertEqual((self.path.read_bytes(), self.path.stat().st_mtime_ns), before)

    def test_utf8_keys_comments_delimiters_and_exact_escapes(self):
        source = (
            ' \t\r\n/* before */"한글"/* between */=/* after equals */"번역 /* not a comment */ //";'
            ' "quote" = "a\\"b\\\\c\\n\\r\\t"; "unicode"="\\UAC00\\U0025\\U0024\\UD83D\\UDE80";'
            ' "é" = "composed"; "e\\U0301" = "decomposed"; " " = "";'
            ' "Key" = "upper"; "key" = "lower"; "literal" = "\\\\U1234";'
            ' "semi=;" = "=;"; "more" = "\\U12345"; "🚀" = "مرحبا"; /* end */'
        )
        self.assertEqual(self.parse(source), {
            "한글": "번역 /* not a comment */ //",
            "quote": 'a"b\\c\n\r\t',
            "unicode": "가%$🚀",
            "é": "composed", "e\u0301": "decomposed", " ": "",
            "Key": "upper", "key": "lower", "literal": "\\U1234",
            "semi=;": "=;", "more": "\u1234" + "5", "🚀": "مرحبا",
        })

    def test_empty_comment_only_and_no_normalizing(self):
        for text in ("", " \r\n\t", "/* empty */"):
            self.assertEqual(self.parse(text), {})
        self.assertEqual(self.parse('"x"="";"X"=" ";"é"="a";"e\\U0301"="b";'),
                         {"x": "", "X": " ", "é": "a", "e\u0301": "b"})

    def test_duplicate_decoded_keys_including_surrogate_pair(self):
        for text in (
            '"PRIVATE_KEY"="one";"PRIVATE_KEY"="two";',
            '"a"="one";"\\U0061"="two";',
            '"é"="one";"\\U00E9"="two";',
            '"🚀"="one";"\\UD83D\\UDE80"="two";',
            '"a\\n"="one";"a\\U000A"="two";',
        ):
            with self.subTest(text=text), self.assertRaisesRegex(CatalogError, "duplicate") as result:
                self.parse(text)
            self.assertNotIn("PRIVATE_KEY", str(result.exception))

    def test_unsupported_grammar_is_all_or_nothing(self):
        for text in (
            '"PRIVATE_KEY"="valid"; malformed PRIVATE_COPY', '/* unclosed',
            '"key"="value"', '"key" "value";', '"key"== "value";',
            '"key"="value";;', '"key";', 'key="value";', '"key"=value;',
            "'key'='value';", '"key"=23;', '"key"=true;', '"key"={};',
            '"key"=(a,b);', '{}', '{"key":"value"}', '"":"value";',
            '""="value";', '"key"="value" "more";', '"key"="unclosed',
            '"key"="abc\\', '// line comment\n"k"="v";',
            '<?xml version="1.0"?><plist><dict/></plist>',
            'bplist00', '#include "other.strings"', '/* ok */ trailing',
        ):
            with self.subTest(text=text), self.assertRaises(CatalogError) as result:
                self.parse(text)
            self.assertNotIn("PRIVATE_KEY", str(result.exception))
            self.assertNotIn("PRIVATE_COPY", str(result.exception))

    def test_malformed_and_unsupported_escapes_rejected(self):
        for value in (
            "\\q", "\\u0061", "\\x41", "\\123", "\\a", "\\b", "\\f", "\\v",
            "\\U", "\\U123", "\\Uzzzz", "\\U１２３４", "\\UD800", "\\UDC00",
            "\\UD800\\U0061", "\\UD800\\UD800", "\\UD800end", "\\UDC00\\UD800",
            "\\UD800🚀", "\\U0000", "\\U0001", "\\U007F", "\\U009F",
            "line\nbreak", "raw\ttab", "raw\rCR", "raw\u2028line", "raw\u2029paragraph",
            "raw\x00", "raw\x7f", "raw\x85", "escaped\\\nline", "escaped\\\r\nline",
        ):
            with self.subTest(value=value), self.assertRaises(CatalogError):
                self.parse('"key"="' + value + '";')
        self.assertEqual(self.parse('"key"="\\U0009\\U000A\\U000D\\U2028\\U2029";'),
                         {"key": "\t\n\r\u2028\u2029"})

    def test_encoding_and_control_refusal_even_in_comments(self):
        for raw in (
            b'\xef\xbb\xbf"k"="v";', b'"k"="\xff";', b'"k"="\xed\xa0\x80";',
            '"k"="v";'.encode("utf-16"), '"k"="v";'.encode("utf-16-le"),
            '"k"="v";'.encode("utf-32"), '"k"="v";'.encode("utf-32-be"),
            b"/* \x00 */", b"/* \x01 */", b"/* \x7f */",
        ):
            with self.subTest(raw=raw), self.assertRaises(CatalogError):
                self.parse(raw)

    def test_exact_limit_and_read_limit_after_small_stat(self):
        prefix, suffix = b'"x"="', b'";'
        count = MAX_INPUT_BYTES - len(prefix) - len(suffix)
        self.assertEqual(len(self.parse(prefix + b"x" * count + suffix)["x"]), count)
        with self.assertRaisesRegex(CatalogError, "4 MiB"):
            self.parse(prefix + b"x" * (count + 1) + suffix)
        observed_path = self.path.with_name("small")
        observed_path.write_bytes(b"")
        observed = observed_path.stat()
        with patch.object(Path, "stat", return_value=observed), \
             patch("l10n_doctor.parser.os.fstat", return_value=observed):
            with self.assertRaisesRegex(CatalogError, "4 MiB"):
                load_apple_catalog(self.path)

    def test_missing_directory_and_explicit_regular_symlink(self):
        with self.assertRaisesRegex(CatalogError, "cannot access"):
            load_apple_catalog(self.path)
        with self.assertRaisesRegex(CatalogError, "regular file"):
            load_apple_catalog(self.path.parent)
        self.path.write_bytes(b'"x"="v";')
        link = self.path.with_name("link")
        try:
            link.symlink_to(self.path)
        except (OSError, NotImplementedError):
            self.skipTest("symlink unavailable")
        self.assertEqual(load_apple_catalog(link), {"x": "v"})


class AppleCLIContract(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="l10n-apple-cli-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.base = self.root / "PRIVATE_PATH base.strings"
        self.target = self.root / "PRIVATE_PATH target.strings"
        self.fixed = self.root / "PRIVATE_PATH target fixed.strings"
        self.manifest = self.root / "PRIVATE_PATH manifest.json"
        self.ignored = self.root / "PRIVATE_PATH unrelated.strings"
        self.ignored.write_bytes(b"unreadable grammar PRIVATE_COPY")
        self.base_map = {"PRIVATE_KEY": "PRIVATE_COPY", "blank": "Go", "score": "%d",
                         "welcome": "%@", "escape": "a\nb {player}", "🚀": "yes",
                         "missing": "Sound"}
        self.target_map = {"PRIVATE_KEY": "다른 문장", "blank": "\t", "score": "%s",
                           "welcome": "%@", "escape": "a\r\nb {other}", "🚀": "예",
                           "extra": "old"}
        self.fixed_map = dict(self.base_map, PRIVATE_KEY="수정된 번역")
        for path, mapping in ((self.base, self.base_map), (self.target, self.target_map),
                              (self.fixed, self.fixed_map)):
            path.write_bytes(apple_catalog(mapping))
        self.doc = {"schema_version": 1, "format": "apple", "base": self.base.name,
                    "placeholders": "printf",
                    "targets": [{"label": "ko-draft", "path": self.target.name},
                                {"label": "ko-fixed", "path": self.fixed.name}]}
        self.write_manifest()

    def write_manifest(self):
        self.manifest.write_bytes(json.dumps(self.doc).encode("ascii"))

    def snapshot(self):
        return {p.name: (p.read_bytes(), p.stat().st_mtime_ns, p.stat().st_mode)
                for p in self.root.iterdir() if p.is_file() and not p.is_symlink()}

    def run_cli(self, *args, cwd=REPO):
        before = self.snapshot()
        process = subprocess.run(
            [sys.executable, "-B", "-m", "l10n_doctor", *map(str, args)],
            cwd=cwd, env=dict(os.environ, PYTHONPATH=str(REPO)), capture_output=True, timeout=30,
        )
        self.assertEqual(self.snapshot(), before)
        return process

    @staticmethod
    def observed(result):
        return result.returncode, result.stdout, result.stderr

    def pair(self, target=None, mode="printf", output="json", coverage=True,
             fmt="apple", base=None):
        args = ["check", "--format", fmt, "--base", base or self.base,
                "--target", target or self.target, "--placeholders", mode]
        if output is not None:
            args.extend(("--output", output))
        if coverage:
            args.append("--show-placeholder-coverage")
        return self.run_cli(*args)

    def batch(self, output="json", fmt="apple", mode="printf", base=None, targets=None):
        args = ["check-many", "--format", fmt, "--base", base or self.base]
        for label, path in (targets if targets is not None else
                            [("ko-fixed", self.fixed), ("ko-draft", self.target)]):
            args += ["--target", label, path]
        args += ["--placeholders", mode]
        if output is not None:
            args += ["--output", output]
        return self.run_cli(*args)

    def assert_invalid(self, process, safe=True):
        self.assertEqual(process.returncode, 2, process.stderr + process.stdout)
        self.assertEqual(process.stdout, b"")
        self.assertTrue(process.stderr)
        self.assertNotIn(b"Traceback", process.stderr)
        if safe:
            for token in PRIVATE:
                self.assertNotIn(token, process.stderr)

    def test_pair_exact_json_equivalent_and_coverage_modes(self):
        json_base = self.root / "base.json"
        json_target = self.root / "target.json"
        json_fixed = self.root / "fixed.json"
        for path, mapping in ((json_base, self.base_map), (json_target, self.target_map),
                              (json_fixed, self.fixed_map)):
            path.write_text(json.dumps(mapping, ensure_ascii=True), encoding="ascii")
        for mode in ("none", "named", "printf"):
            for output in (None, "text", "json"):
                for coverage in (False, True):
                    for apple, flat, status in ((self.target, json_target, 1), (self.fixed, json_fixed, 0)):
                        with self.subTest(mode=mode, output=output, coverage=coverage, status=status):
                            candidate = self.pair(apple, mode, output, coverage)
                            reference = self.pair(flat, mode, output, coverage, "json", json_base)
                            self.assertEqual(self.observed(candidate), self.observed(reference))
                            self.assertEqual(candidate.returncode, status, candidate.stderr)
                            self.assertEqual(candidate.stderr, b"")
        report = json.loads(self.pair().stdout)
        self.assertEqual([(x["key"], x["code"]) for x in report["findings"]], [
            ("blank", "empty_translation"), ("extra", "extra_key"),
            ("missing", "missing_key"), ("score", "placeholder_mismatch"),
        ])
        self.assertEqual(report["placeholder_coverage"]["skipped_unsupported"], [
            {"key": "welcome", "base_unsupported": True, "target_unsupported": True},
        ])

    def test_batch_and_manifest_exact_parity_with_json_counts(self):
        paths = [self.root / (name + ".json") for name in ("base", "target", "fixed")]
        for path, mapping in zip(paths, (self.base_map, self.target_map, self.fixed_map)):
            path.write_text(json.dumps(mapping, ensure_ascii=True), encoding="ascii")
        for mode in ("none", "named", "printf"):
            self.doc["placeholders"] = mode
            self.write_manifest()
            for output in (None, "json", "text"):
                with self.subTest(mode=mode, output=output):
                    result = self.batch(output, mode=mode)
                    args = ["check-manifest", self.manifest]
                    if output:
                        args += ["--output", output]
                    manifest = self.run_cli(*args, cwd=self.root)
                    self.assertEqual(self.observed(manifest), self.observed(result))
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertEqual(result.stderr, b"")
                    for token in PRIVATE:
                        self.assertNotIn(token, result.stdout)
                    reference = self.batch(output, "json", mode, paths[0],
                                           [("ko-draft", paths[1]), ("ko-fixed", paths[2])])
                    if output == "json":
                        actual = json.loads(result.stdout)
                        self.assertEqual(actual["format"], "apple")
                        actual["format"] = "json"
                        self.assertEqual(actual, json.loads(reference.stdout))
                    else:
                        self.assertEqual(result.stdout.replace(b"Format: apple", b"Format: json", 1),
                                         reference.stdout)
        report = json.loads(self.batch().stdout)
        self.assertEqual(report["summary"]["finding_records"], 4)
        self.assertEqual(report["summary"]["placeholder_coverage"]["skipped_unsupported"], 2)

    def test_atomic_late_invalid_and_private_arguments(self):
        self.fixed.write_text('"PRIVATE_KEY"="PRIVATE_COPY"; "malformed"="\\q";', encoding="utf-8")
        self.assert_invalid(self.batch())
        self.assert_invalid(self.run_cli("check-manifest", self.manifest, "--output", "json"))
        self.assert_invalid(self.pair(self.fixed))
        self.assert_invalid(self.run_cli("check-many", "--format", "apple",
                                         "--base", self.base, "--target", "PRIVATE_LABEL!", self.fixed))
        self.assert_invalid(self.run_cli("check-many", "--format", "apple",
                                         "--base", self.base, "--target", "ko", self.fixed, "--unknown",
                                         "PRIVATE_COPY"))
        self.assert_invalid(self.run_cli("--unknown", "--", "check-many",
                                         "--format", "apple", "--base", self.base,
                                         "--target", "ko", self.fixed, "--output", "json"))
        self.doc["targets"][1]["path"] = "../PRIVATE_PATH outside.strings"
        self.write_manifest()
        self.assert_invalid(self.run_cli("check-manifest", self.manifest))

    def test_explicit_format_and_help(self):
        for command in ("check", "check-many", "check-manifest"):
            result = self.run_cli(command, "--help")
            self.assertEqual(result.returncode, 0)
            self.assertIn(b"apple", result.stdout)
        self.assert_invalid(self.pair(fmt="json"))
        self.assert_invalid(self.pair(fmt="android"))
        self.assertEqual(self.run_cli("--", "check", "--format=apple", "--base", self.base,
                                      "--target", self.fixed).returncode, 0)
        self.assertEqual(self.run_cli("--", "check", "--format", "apple", "--base", self.base,
                                      "--target", self.fixed).returncode, 0)
        self.assertEqual(self.run_cli("check", "--fo=apple", "--base", self.base,
                                      "--target", self.fixed).returncode, 0)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "FIFO unavailable")
    def test_fifo_and_directory_refused_without_blocking(self):
        fifo = self.root / "PRIVATE_PATH pipe"
        os.mkfifo(fifo)
        self.assert_invalid(self.batch(targets=[("ko", fifo)]))
        self.assert_invalid(self.pair(self.root))


if __name__ == "__main__":
    unittest.main()
