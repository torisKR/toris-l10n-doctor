"""Actual CLI acceptance for opt-in placeholder coverage, not new validation."""

import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from l10n_doctor.policy import compare_catalogs, compare_with_placeholder_coverage

REPO = Path(__file__).resolve().parents[1]


class PlaceholderCoverageTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="coverage [synthetic] ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.base = self.root / "reference (en).json"
        self.target = self.root / "번역 (ko).json"

    def write(self, base, target):
        self.base.write_text(json.dumps(base, ensure_ascii=False), encoding="utf-8")
        self.target.write_text(json.dumps(target, ensure_ascii=False), encoding="utf-8")

    def snapshot(self):
        return sorted((p.name, p.read_bytes(), p.stat().st_mtime_ns)
                      for p in self.root.iterdir() if p.is_file())

    def run_cli(self, mode="none", output="json", coverage=True, *options):
        command = [
            sys.executable, "-B", "-m", "l10n_doctor", "check", "--format", "json",
            "--base", str(self.base), "--target", str(self.target), "--output", output,
            "--placeholders", mode,
        ]
        if coverage:
            command.append("--show-placeholder-coverage")
        return subprocess.run(command + list(options), cwd=REPO, capture_output=True, timeout=20)

    def verify(self, base, target, mode, expected_coverage, expected_status):
        self.write(base, target)
        initial = self.snapshot()
        default = self.run_cli(mode, coverage=False)
        actual = self.run_cli(mode)
        self.assertEqual(actual.returncode, expected_status, actual.stderr)
        self.assertEqual(default.returncode, expected_status, default.stderr)
        self.assertEqual(actual.stderr, b"")
        self.assertEqual(default.stderr, b"")
        report = json.loads(actual.stdout)
        coverage = report.pop("placeholder_coverage")
        self.assertEqual(report, json.loads(default.stdout))
        self.assertEqual(coverage, expected_coverage)
        groups = [
            coverage["checked_keys"],
            [v["key"] for v in coverage["skipped_unsupported"]],
            coverage["skipped_empty_translation_keys"],
            coverage["not_checked_disabled_keys"],
        ]
        self.assertTrue(all(group == sorted(group) for group in groups))
        flattened = [key for group in groups for key in group]
        self.assertEqual(sorted(flattened), sorted(set(base) & set(target)))
        self.assertEqual(len(flattened), coverage["shared_keys"])
        for row in coverage["skipped_unsupported"]:
            self.assertEqual(set(row), {"key", "base_unsupported", "target_unsupported"})
            self.assertTrue(row["base_unsupported"] or row["target_unsupported"])
            self.assertEqual(type(row["base_unsupported"]), bool)
            self.assertEqual(type(row["target_unsupported"]), bool)
        default_text = self.run_cli(mode, output="text", coverage=False)
        covered_text = self.run_cli(mode, output="text")
        self.assertEqual(default_text.returncode, covered_text.returncode)
        self.assertEqual(covered_text.returncode, expected_status)
        self.assertEqual(default_text.stderr, b"")
        self.assertEqual(covered_text.stderr, b"")
        self.assertTrue(covered_text.stdout.startswith(default_text.stdout))
        self.assertTrue(covered_text.stdout.isascii())
        self.assertEqual(self.snapshot(), initial)
        self.write(dict(reversed(list(base.items()))), dict(reversed(list(target.items()))))
        self.assertEqual(self.run_cli(mode).stdout, actual.stdout)
        self.assertEqual(self.run_cli(mode, output="text").stdout, covered_text.stdout)
        return report, covered_text.stdout

    def test_named_actual_syntax_partition_and_existing_findings(self):
        base = {
            "source-only": "private source phrase",
            "blank": "Required {id}",
            "both-blank": "",
            "base-blank": "",
            "base-bad": "{id:02} private source phrase",
            "target-bad": "{id}",
            "both-bad": "literal {",
            "escaped": "{{literal}}",
            "triple": "{{{id}}}",
            "plain": "private source phrase",
            "repeated": "{id}{id}",
            "앱\n\x1b[2J": "{x}",
        }
        target = {
            "target-only": "private translated phrase",
            "blank": "\u2003\t",
            "both-blank": " ",
            "base-blank": "{new}",
            "base-bad": "{other}",
            "target-bad": "{count, plural, other {item}}",
            "both-bad": "literal }",
            "escaped": "private translated phrase",
            "triple": "{id}",
            "plain": "private translated phrase",
            "repeated": "{id}",
            "앱\n\x1b[2J": "{x}",
        }
        report, output = self.verify(base, target, "named", {
            "mode": "named",
            "shared_keys": 11,
            "checked_keys": ["base-blank", "both-blank", "escaped", "plain", "repeated", "triple", "앱\n\x1b[2J"],
            "skipped_unsupported": [
                {"key": "base-bad", "base_unsupported": True, "target_unsupported": False},
                {"key": "both-bad", "base_unsupported": True, "target_unsupported": True},
                {"key": "target-bad", "base_unsupported": False, "target_unsupported": True},
            ],
            "skipped_empty_translation_keys": ["blank"],
            "not_checked_disabled_keys": [],
        }, 1)
        self.assertEqual([(f["key"], f["code"]) for f in report["findings"]], [
            ("base-blank", "placeholder_mismatch"),
            ("blank", "empty_translation"),
            ("repeated", "placeholder_mismatch"),
            ("source-only", "missing_key"),
            ("target-only", "extra_key"),
        ])
        self.assertIn(b"11 shared | 7 checked | 3 unsupported | 1 empty translation | 0 disabled", output)
        self.assertIn(b'- skipped_unsupported "both-bad": base, target', output)
        self.assertIn(b'"\\uc571\\n\\u001b[2J"', output)
        self.assertNotIn(b"private source phrase", output)
        self.assertNotIn(b"private translated phrase", output)
        self.assertNotIn(b"\x1b", output)

    def test_printf_actual_mixed_escapes_and_positions(self):
        base = {"mixed": "%1$s %d", "type-conflict": "%1$s %1$d", "percent": "100%",
                "flag": "%s", "both-bad": "%f", "esc": "%%%s", "position": "%s %d",
                "repeat": "%1$s %1$s", "boundary": "%9999$d", "other-style": "{name}",
                "blank": "%d", "base-blank": "", "both-blank": ""}
        target = {"mixed": "%d", "type-conflict": "%1$s", "percent": "plain",
                  "flag": "%02d", "both-bad": "%@", "esc": "%1$s", "position": "%2$d %1$s",
                  "repeat": "%1$s", "boundary": "%10000$d", "other-style": "{other}",
                  "blank": "", "base-blank": "%d", "both-blank": " "}
        skipped = [
            {"key": "both-bad", "base_unsupported": True, "target_unsupported": True},
            {"key": "boundary", "base_unsupported": False, "target_unsupported": True},
            {"key": "flag", "base_unsupported": False, "target_unsupported": True},
            {"key": "mixed", "base_unsupported": True, "target_unsupported": False},
            {"key": "percent", "base_unsupported": True, "target_unsupported": False},
            {"key": "type-conflict", "base_unsupported": True, "target_unsupported": False},
        ]
        report, _ = self.verify(base, target, "printf", {
            "mode": "printf", "shared_keys": 13,
            "checked_keys": ["base-blank", "both-blank", "esc", "other-style", "position", "repeat"],
            "skipped_unsupported": skipped,
            "skipped_empty_translation_keys": ["blank"],
            "not_checked_disabled_keys": [],
        }, 1)
        self.assertEqual([(f["key"], f["code"]) for f in report["findings"]], [
            ("base-blank", "placeholder_mismatch"),
            ("blank", "empty_translation"),
            ("repeat", "placeholder_mismatch"),
        ])

    def test_mode_none_never_guesses_and_distinguishes_empty_finding(self):
        base = {"a": "{broken", "b": "%1$s %d", "c": "", "d": "normal", "missing": "x"}
        target = {"a": "plain", "b": "%@",
                  "c": "{token}", "d": "  ", "extra": "x"}
        self.verify(base, target, "none", {
            "mode": "none", "shared_keys": 4,
            "checked_keys": [], "skipped_unsupported": [],
            "skipped_empty_translation_keys": ["d"],
            "not_checked_disabled_keys": ["a", "b", "c"],
        }, 1)
        with patch("l10n_doctor.policy._named", side_effect=AssertionError("named unexpectedly called")), \
             patch("l10n_doctor.policy._printf", side_effect=AssertionError("printf unexpectedly called")):
            findings, coverage = compare_with_placeholder_coverage(base, target)
            self.assertEqual(findings, compare_catalogs(base, target))
            self.assertEqual(coverage["not_checked_disabled_keys"], ["a", "b", "c"])

    def test_clean_but_skipped_and_empty_catalogs(self):
        for mode, a, b in (("named", "{unsupported:02}", "{other}"),
                           ("printf", "%@", "%s")):
            with self.subTest(mode=mode):
                self.verify({"a": a}, {"a": b}, mode, {
                    "mode": mode, "shared_keys": 1,
                    "checked_keys": [],
                    "skipped_unsupported": [{"key": "a", "base_unsupported": True, "target_unsupported": False}],
                    "skipped_empty_translation_keys": [],
                    "not_checked_disabled_keys": [],
                }, 0)
        for mode in ("none", "named", "printf"):
            with self.subTest(empty_mode=mode):
                self.verify({}, {}, mode, {
                    "mode": mode, "shared_keys": 0,
                    "checked_keys": [], "skipped_unsupported": [],
                    "skipped_empty_translation_keys": [], "not_checked_disabled_keys": [],
                }, 0)

    def test_grammar_boundaries_remain_conservative(self):
        self.verify(
            {"long-good": "{" + "x" * 64 + "}", "long-bad": "{" + "y" * 65 + "}"},
            {"long-good": "{" + "x" * 64 + "}", "long-bad": "plain"}, "named",
            {"mode": "named", "shared_keys": 2, "checked_keys": ["long-good"],
             "skipped_unsupported": [{"key": "long-bad", "base_unsupported": True, "target_unsupported": False}],
             "skipped_empty_translation_keys": [], "not_checked_disabled_keys": []}, 0)
        self.verify(
            {"implicit-good": "%d" * 9999, "implicit-bad": "%d" * 10000},
            {"implicit-good": "%d" * 9999, "implicit-bad": "plain"}, "printf",
            {"mode": "printf", "shared_keys": 2, "checked_keys": ["implicit-good"],
             "skipped_unsupported": [{"key": "implicit-bad", "base_unsupported": True, "target_unsupported": False}],
             "skipped_empty_translation_keys": [], "not_checked_disabled_keys": []}, 0)

    def test_input_error_atomic_and_output_failure_no_traceback(self):
        for role in (self.base, self.target):
            self.write({}, {})
            role.write_bytes(b'{"q":42}')
            before = self.snapshot()
            for mode in ("none", "named", "printf"):
                for output in ("json", "text"):
                    normal = self.run_cli(mode, output, False)
                    covered = self.run_cli(mode, output, True)
                    self.assertEqual(normal.returncode, 2)
                    self.assertEqual(covered.returncode, 2)
                    self.assertEqual(normal.stdout, b"")
                    self.assertEqual(covered.stdout, b"")
                    self.assertEqual(normal.stderr, covered.stderr)
            self.assertEqual(before, self.snapshot())
        self.write({"line": "{x}"}, {"line": "{other}"})
        read_fd, write_fd = os.pipe()
        os.close(read_fd)
        with os.fdopen(write_fd, "wb", buffering=0) as destination:
            result = subprocess.run(
                [sys.executable, "-B", "-m", "l10n_doctor", "check", "--format", "json",
                 "--base", str(self.base), "--target", str(self.target), "--placeholders",
                 "named", "--show-placeholder-coverage", "--output", "json"],
                cwd=REPO, stdout=destination, stderr=subprocess.PIPE, timeout=20,
            )
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(b"error: unable to write report", result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)
        self.assertNotIn(b"Exception ignored", result.stderr)

    def test_seeded_actual_large_partition_and_deterministic_report(self):
        rng = random.Random(916)
        forms = ["plain", "{x}", "{x:2}", "{{escaped}}", "%1$s %d", "{",
                 " ", "", "{x}{x}", "{y}", "한국어"]
        # Independent label for each selected form, rather than importing lexers.
        unsupported = {"{x:2}", "{"}
        base = {f"k{i:04d}": rng.choice(forms) for i in range(1200) if rng.random() < .9}
        target = {f"k{i:04d}": rng.choice(forms) for i in range(1200) if rng.random() < .9}
        coverage = {"mode": "named", "shared_keys": len(set(base) & set(target)),
                    "checked_keys": [], "skipped_unsupported": [],
                    "skipped_empty_translation_keys": [], "not_checked_disabled_keys": []}
        for key in sorted(set(base) & set(target)):
            if base[key].strip() and not target[key].strip():
                coverage["skipped_empty_translation_keys"].append(key)
            elif base[key] in unsupported or target[key] in unsupported:
                coverage["skipped_unsupported"].append({
                    "key": key, "base_unsupported": base[key] in unsupported,
                    "target_unsupported": target[key] in unsupported,
                })
            else:
                coverage["checked_keys"].append(key)
        self.verify(base, target, "named", coverage, 1)


if __name__ == "__main__":
    unittest.main()
