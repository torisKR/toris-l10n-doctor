"""Black-box tests: enter through the same module command as users."""

import json
import os
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]


class CLIContractTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="l10n doctor [test] & ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.base = self.root / "base #1.json"
        self.target = self.root / "target (ko).json"
        self.base.write_bytes(b"{}")
        self.target.write_bytes(b"{}")

    def write(self, base, target):
        for path, data in [(self.base, base), (self.target, target)]:
            path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def run_cli(self, *options, output="json"):
        return subprocess.run(
            [sys.executable, "-B", "-m", "l10n_doctor", "check", "--format", "json",
             "--base", str(self.base), "--target", str(self.target),
             "--output", output, *options],
            cwd=REPO, capture_output=True, timeout=20,
        )

    def snapshot(self):
        return sorted((p.name, p.read_bytes(), p.stat().st_mtime_ns)
                      for p in self.root.iterdir() if p.is_file())

    def report(self, result, exit_status):
        self.assertEqual(result.returncode, exit_status, result.stderr)
        self.assertEqual(result.stderr, b"")
        report = json.loads(result.stdout)
        self.assertEqual(set(report), {"schema_version", "status", "base_keys", "target_keys", "findings"})
        self.assertEqual(report["schema_version"], 1)
        self.assertEqual(report["status"], "clean" if exit_status == 0 else "findings")
        return report

    def test_clean_empty_catalogs(self):
        report = self.report(self.run_cli(), 0)
        self.assertEqual((report["base_keys"], report["target_keys"], report["findings"]), (0, 0, []))

    def test_actual_key_and_blank_findings_no_translation_text(self):
        self.write({"a-missing": "secret source", "b-blank": "required", "d-both": "", "e-good": "a"},
                   {"c-extra": "secret target", "b-blank": "\u2003\t", "d-both": " ", "e-good": "b"})
        before = self.snapshot()
        result = self.run_cli()
        report = self.report(result, 1)
        self.assertEqual((report["base_keys"], report["target_keys"]), (4, 4))
        self.assertEqual([(f["key"], f["code"]) for f in report["findings"]],
                         [("a-missing", "missing_key"), ("b-blank", "empty_translation"), ("c-extra", "extra_key")])
        self.assertNotIn(b"secret source", result.stdout)
        self.assertNotIn(b"secret target", result.stdout)
        self.assertEqual(self.snapshot(), before)

    def test_mode_opt_in_and_canonical_labels(self):
        self.write({"hello": "Welcome, {name} {name}", "score": "%s %d"},
                   {"hello": "{name}", "score": "%2$d %1$s"})
        self.report(self.run_cli(), 0)
        named = self.report(self.run_cli("--placeholders", "named"), 1)
        self.assertEqual(named["findings"], [{
            "code": "placeholder_mismatch", "key": "hello", "detail": "Supported placeholder signatures differ.",
            "base_placeholders": ["{name}", "{name}"], "target_placeholders": ["{name}"],
        }])
        self.report(self.run_cli("--placeholders", "printf"), 0)
        self.write({"hello": "%s %d"}, {"hello": "%d %s"})
        actual = self.report(self.run_cli("--placeholders", "printf"), 1)["findings"][0]
        self.assertEqual(actual["base_placeholders"], ["%1$s", "%2$d"])
        self.assertEqual(actual["target_placeholders"], ["%1$d", "%2$s"])

    def test_unsupported_placeholder_not_partially_inferred(self):
        self.write({"plural": "{count, plural, one {item} other {items}}", "plain": "100% %s"},
                   {"plural": "{noun}", "plain": "%d"})
        self.report(self.run_cli("--placeholders", "named"), 0)
        self.report(self.run_cli("--placeholders", "printf"), 0)

    def test_control_and_unicode_keys_safe_and_exact(self):
        self.write({"line\n\x1b[2J": "a", "앱.시작": "b", "e\u0301": "c"},
                   {"é": "c", "앱.시작": "d"})
        before = self.snapshot()
        actual = self.run_cli(output="text")
        self.assertEqual(actual.returncode, 1, actual.stderr)
        self.assertNotIn(b"\x1b", actual.stdout)
        self.assertIn(b'"line\\n\\u001b[2J"', actual.stdout)
        self.assertIn(b'"\\u00e9"', actual.stdout)
        self.assertEqual(len(actual.stdout.splitlines()), 5)
        json_result = self.report(self.run_cli(), 1)
        self.assertEqual([(f["key"], f["code"]) for f in json_result["findings"]],
                         [("e\u0301", "missing_key"), ("line\n\x1b[2J", "missing_key"), ("é", "extra_key")])
        self.assertEqual(self.snapshot(), before)

    def test_invalid_inputs_no_partial_stdout(self):
        for role, path in [("base", self.base), ("target", self.target)]:
            for raw in [b"not-json", b'{"k":"a","k":"b"}', b'{"k":42}',
                        b'{"":"x"}', b'{"k":"\\ud800"}', b'\xef\xbb\xbf{}']:
                with self.subTest(role=role, raw=raw):
                    self.base.write_bytes(b"{}")
                    self.target.write_bytes(b"{}")
                    path.write_bytes(raw)
                    before = self.snapshot()
                    for fmt in ("json", "text"):
                        result = self.run_cli(output=fmt)
                        self.assertEqual(result.returncode, 2, result.stderr)
                        self.assertEqual(result.stdout, b"")
                        self.assertIn(f"error: {role} catalog:".encode(), result.stderr)
                        self.assertNotIn(b"Traceback", result.stderr)
                    self.assertEqual(self.snapshot(), before)

    def test_missing_file_is_invalid(self):
        self.target.unlink()
        result = self.run_cli()
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b"")
        self.assertIn(b"target catalog:", result.stderr)
        self.assertFalse(self.target.exists())

    def test_report_output_failure_exit_two_without_traceback(self):
        # Prepare a pipe without a reader before launching the command.
        # This exercises a real stdout failure without timing assumptions.
        read_fd, write_fd = os.pipe()
        os.close(read_fd)
        with os.fdopen(write_fd, "wb", buffering=0) as destination:
            result = subprocess.run(
                [sys.executable, "-B", "-m", "l10n_doctor", "check", "--format", "json",
                 "--base", str(self.base), "--target", str(self.target), "--output", "json"],
                cwd=REPO, stdout=destination, stderr=subprocess.PIPE, timeout=20,
            )
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(b"error: unable to write report", result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)
        self.assertNotIn(b"Exception ignored", result.stderr)

    def test_invalid_cli_options_exit_two(self):
        result = self.run_cli("--placeholders", "unsupported")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b"")
        self.assertIn(b"invalid choice", result.stderr)

    def test_default_text_and_help_version(self):
        for args, expected in ((["--help"], b"check"), (["--version"], b"0.1.0")):
            result = subprocess.run([sys.executable, "-B", "-m", "l10n_doctor", *args],
                                    cwd=REPO, capture_output=True, timeout=20)
            self.assertEqual(result.returncode, 0)
            self.assertIn(expected, result.stdout)
        result = subprocess.run([sys.executable, "-B", "-m", "l10n_doctor", "check", "--format", "json",
                                 "--base", str(self.base), "--target", str(self.target)],
                                cwd=REPO, capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 0)
        self.assertTrue(result.stdout.startswith(b"Toris L10n Doctor: clean"))

    def test_seeded_black_box_model_and_byte_determinism(self):
        rng = random.Random(608)
        keys = ["menu." + str(i) for i in range(14)] + ["가", "é", "e\u0301", "\U0001f680"]
        values = ["Game", "", " ", "\t", "\u2003", "시작", "Weiter"]
        for iteration in range(32):
            base = {k: rng.choice(values) for k in keys if rng.random() < 0.8}
            target = {k: rng.choice(values) for k in keys if rng.random() < 0.8}
            expected = []
            for key in sorted(set(base) | set(target)):
                if key not in target:
                    code = "missing_key"
                elif key not in base:
                    code = "extra_key"
                elif base[key].strip() and not target[key].strip():
                    code = "empty_translation"
                else:
                    continue
                expected.append((key, code))
            self.write(base, target)
            snapshot = self.snapshot()
            result = self.run_cli()
            actual = self.report(result, int(bool(expected)))
            self.assertEqual([(f["key"], f["code"]) for f in actual["findings"]], expected, iteration)
            self.assertEqual((actual["base_keys"], actual["target_keys"]), (len(base), len(target)))
            self.assertEqual(self.snapshot(), snapshot)
            self.write(dict(reversed(list(base.items()))), dict(reversed(list(target.items()))))
            self.assertEqual(self.run_cli().stdout, result.stdout, iteration)


if __name__ == "__main__":
    unittest.main()
