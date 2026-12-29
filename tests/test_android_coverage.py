"""Integration checks: valid simple Android XML and the opt-in coverage report."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from xml.sax.saxutils import escape

REPO = Path(__file__).resolve().parents[1]


def xml_map(mapping):
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<resources>\n' +
            ''.join(f'<string name="{key}">{escape(value)}</string>\n'
                    for key, value in mapping.items()) + '</resources>\n').encode("utf-8")


class AndroidCoverageTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="l10n Android coverage ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.base = self.root / "base (en)"
        self.target = self.root / "target (ko)"

    def snapshot(self):
        return sorted((p.name, p.read_bytes(), p.stat().st_mtime_ns)
                      for p in self.root.iterdir() if p.is_file())

    def run_cli(self, fmt="android", mode="printf", output="json", opt=True,
                base=None, target=None):
        command = [sys.executable, "-B", "-m", "l10n_doctor", "check",
                   "--format", fmt, "--base", str(self.base if base is None else base),
                   "--target", str(self.target if target is None else target),
                   "--placeholders", mode, "--output", output]
        if opt:
            command.append("--show-placeholder-coverage")
        return subprocess.run(command, cwd=REPO, capture_output=True, timeout=20)

    def valid(self, result, status):
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertEqual(result.stderr, b"")
        return json.loads(result.stdout)

    def test_android_sample_and_fixed_pair(self):
        root = REPO / "examples" / "android"
        base = root / "values" / "strings.xml"
        for target_dir, status, shared, checked, excluded in [
            ("values-ko", 1, 3, ["game_welcome", "menu_play"], ["game_pause"]),
            ("values-ko-fixed", 0, 4, ["game_pause", "game_welcome", "menu_play", "menu_sound"], []),
        ]:
            target = root / target_dir / "strings.xml"
            before = [(p.read_bytes(), p.stat().st_mtime_ns) for p in (base, target)]
            report = self.valid(self.run_cli(base=base, target=target), status)
            self.assertEqual(report.pop("placeholder_coverage"), {
                "mode": "printf", "shared_keys": shared,
                "checked_keys": checked, "skipped_unsupported": [],
                "skipped_empty_translation_keys": excluded, "not_checked_disabled_keys": [],
            })
            default = self.valid(self.run_cli(opt=False, base=base, target=target), status)
            self.assertEqual(default, report)
            self.assertEqual(before, [(p.read_bytes(), p.stat().st_mtime_ns) for p in (base, target)])

    def test_same_decoded_values_match_json_coverage_for_every_mode(self):
        base = {
            "blank": "{x} %s", "both_blank": "", "base_blank": "",
            "named_unsupported": "{x:02}", "printf_unsupported": "%1$s %d",
            "both_unsupported": "{x:2} %@", "named_escape": "{{{x}}}",
            "printf_escape": "%%%s", "printf_mismatch": "%1$s %1$s",
            "named_mismatch": "{x}{x}", "reordered": "%s %d",
            "private": "합성 private source value", "missing": "old",
        }
        target = {
            "blank": "\u2003", "both_blank": " ", "base_blank": "{new} %s",
            "named_unsupported": "{y}", "printf_unsupported": "%d",
            "both_unsupported": "{x:3} %f", "named_escape": "{x}",
            "printf_escape": "%1$s", "printf_mismatch": "%1$s",
            "named_mismatch": "{x}", "reordered": "%2$d %1$s",
            "private": "합성 private target value", "extra": "new",
        }
        expected = {
            "named": (
                ["base_blank", "both_blank", "named_escape", "named_mismatch", "printf_escape",
                 "printf_mismatch", "printf_unsupported", "private", "reordered"],
                [{"key": "both_unsupported", "base_unsupported": True, "target_unsupported": True},
                 {"key": "named_unsupported", "base_unsupported": True, "target_unsupported": False}],
                [],
            ),
            "printf": (
                ["base_blank", "both_blank", "named_escape", "named_mismatch", "named_unsupported",
                 "printf_escape", "printf_mismatch", "private", "reordered"],
                [{"key": "both_unsupported", "base_unsupported": True, "target_unsupported": True},
                 {"key": "printf_unsupported", "base_unsupported": True, "target_unsupported": False}],
                [],
            ),
            "none": ([], [], sorted((set(base) & set(target)) - {"blank"})),
        }
        for mode, (checked, skipped, disabled) in expected.items():
            with self.subTest(mode=mode):
                results = {}
                for fmt in ("json", "android"):
                    encoder = (lambda value: json.dumps(value, ensure_ascii=False).encode("utf-8")) if fmt == "json" else xml_map
                    self.base.write_bytes(encoder(base))
                    self.target.write_bytes(encoder(target))
                    snapshot = self.snapshot()
                    default = self.run_cli(fmt, mode, opt=False)
                    covered = self.run_cli(fmt, mode)
                    report = self.valid(covered, 1)
                    self.assertEqual(report.pop("placeholder_coverage"), {
                        "mode": mode, "shared_keys": 12, "checked_keys": checked,
                        "skipped_unsupported": skipped, "skipped_empty_translation_keys": ["blank"],
                        "not_checked_disabled_keys": disabled,
                    })
                    self.assertEqual(self.valid(default, 1), report)
                    normal_text = self.run_cli(fmt, mode, "text", False)
                    coverage_text = self.run_cli(fmt, mode, "text")
                    self.assertEqual(normal_text.returncode, 1)
                    self.assertEqual(coverage_text.returncode, 1)
                    self.assertTrue(coverage_text.stdout.startswith(normal_text.stdout))
                    self.assertTrue(coverage_text.stdout.isascii())
                    for result in (default, covered, normal_text, coverage_text):
                        self.assertNotIn(b"private source value", result.stdout)
                        self.assertNotIn(b"private target value", result.stdout)
                        self.assertEqual(result.stderr, b"")
                    self.assertEqual(snapshot, self.snapshot())
                    results[fmt] = (default.stdout, covered.stdout, normal_text.stdout, coverage_text.stdout)
                self.assertEqual(results["json"], results["android"])

    def test_xml_decoded_tokens_and_clean_unsupported_are_not_xml_errors(self):
        self.base.write_bytes(
            b"<resources><string name='valid_named'>&#123;x&#125;</string>"
            b"<string name='valid_printf'>&#37;1$s</string>"
            b"<string name='unknown_named'>&#123;x:02&#125;</string>"
            b"<string name='unknown_printf'>&#37;02d</string></resources>"
        )
        self.target.write_bytes(xml_map({
            "valid_named": "{x}", "valid_printf": "%s",
            "unknown_named": "{other}", "unknown_printf": "%d",
        }))
        for mode, unsupported in (("named", "unknown_named"), ("printf", "unknown_printf")):
            report = self.valid(self.run_cli(mode=mode), 0)
            c = report["placeholder_coverage"]
            self.assertEqual(c["skipped_unsupported"], [
                {"key": unsupported, "base_unsupported": True, "target_unsupported": False}
            ])
            self.assertEqual(c["shared_keys"], 4)
            self.assertEqual(len(c["checked_keys"]), 3)
            self.assertEqual(report["findings"], [])

    def test_invalid_xml_still_atomic_with_coverage(self):
        empty = b"<resources/>"
        cases = [
            b"<resources><string name='a'/><string name='a'/></resources>",
            b"<resources><string name='a'><b>unsupported</b></string></resources>",
            b"<resources><string name='a' translatable='false'/></resources>",
            b"<resources><string-array name='a'><item>x</item></string-array></resources>",
            b"<resources><string name='a'>&#0;</string></resources>",
            b"<resources><string name='a'>&#64;string/x</string></resources>",
            "<resources/>".encode("utf-16-le"),
            "<resources/>".encode("utf-16-be"),
            "<resources/>".encode("utf-32-le"),
            "<resources/>".encode("utf-32-be"),
            b'{"a":"b"}',
        ]
        for role in (self.base, self.target):
            for raw in cases:
                self.base.write_bytes(empty)
                self.target.write_bytes(empty)
                role.write_bytes(raw)
                before = self.snapshot()
                for output in ("json", "text"):
                    normal = self.run_cli(output=output, opt=False)
                    covered = self.run_cli(output=output)
                    self.assertEqual(normal.returncode, 2)
                    self.assertEqual(covered.returncode, 2)
                    self.assertEqual(normal.stdout, b"")
                    self.assertEqual(covered.stdout, b"")
                    self.assertEqual(normal.stderr, covered.stderr)
                    self.assertNotIn(b"Traceback", covered.stderr)
                self.assertEqual(before, self.snapshot())


if __name__ == "__main__":
    unittest.main()
