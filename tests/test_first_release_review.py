"""Exercise the documented standalone release review from a separate project."""
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "docs/FIRST_RELEASE_REVIEW.md"
ARCHIVE = "tools/l10n-doctor.pyz"
ROLE_ARGS = [
    "--format", "json",
    "--before-base", "locale-review/before-en.json",
    "--before-target", "locale-review/before-ko.json",
    "--after-base", "locale-review/after-en.json",
]
COPY_CODE = "import shutil; shutil.copytree('examples/release', '../l10n-game-demo/locale-review')"


def snapshot(folder):
    return {
        p.relative_to(folder).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns)
        for p in folder.rglob("*") if p.is_file()
    }


class FirstReleaseReview(unittest.TestCase):
    def documented(self, label, expected, redirect=None):
        # Match the literal argv (including the deliberate shell redirection)
        # before executing it without a shell. Never evaluate arbitrary Markdown.
        guide = GUIDE.read_text(encoding="utf-8")
        marker = r"<!-- test: " + re.escape(label) + r" -->\n```sh\n([^\n]+)\n```"
        lines = re.findall(marker, guide)
        self.assertEqual(len(lines), 1, label)
        tokens = ["python3", "-B", *expected]
        if redirect is not None:
            tokens.extend([">", redirect])
        self.assertEqual(shlex.split(lines[0]), tokens)
        return [sys.executable, "-B", *expected]

    @staticmethod
    def run_local(args, cwd):
        env = dict(os.environ)
        env.pop("PYTHONPATH", None)
        env["PYTHONNOUSERSITE"] = "1"
        return subprocess.run(
            args, cwd=cwd, env=env, capture_output=True, timeout=30,
        )

    def test_external_project_actual_example_and_report(self):
        with tempfile.TemporaryDirectory(prefix="l10n-first-review-") as temporary:
            parent = Path(temporary) / "게임 프로젝트 parent"
            parent.mkdir()
            source = parent / "toris-l10n-doctor"
            source.mkdir()
            for folder in ("scripts", "l10n_doctor", "examples/release"):
                dest = source / folder
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(ROOT / folder, dest)
            shutil.copyfile(ROOT / "LICENSE", source / "LICENSE")
            source_before = snapshot(source)
            project = parent / "l10n-game-demo"
            project.mkdir()
            (project / "tools").mkdir()
            sentinel = project / "README.md"
            sentinel.write_text("An unrelated project, not the tool checkout.", encoding="utf-8")
            initial = snapshot(project)

            build = self.documented("build", [
                "scripts/build_zipapp.py", "--output", "../l10n-game-demo/tools/l10n-doctor.pyz",
            ])
            result = self.run_local(build, source)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"", b""))
            copy = self.documented("copy", ["-c", COPY_CODE])
            result = self.run_local(copy, source)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"", b""))
            self.assertEqual(snapshot(source), source_before)
            self.assertEqual(snapshot(project / "locale-review"), snapshot(source / "examples/release"))
            self.assertEqual((project / "README.md").read_bytes(), initial["README.md"][0])
            archive_before = snapshot(project / "tools")
            self.assertEqual(set(archive_before), {"l10n-doctor.pyz"})
            copied_before = snapshot(project)

            # Refused repeats must preserve the chosen archive and copied catalogs.
            self.assertEqual(self.run_local(build, source).returncode, 2)
            self.assertNotEqual(self.run_local(copy, source).returncode, 0)
            self.assertEqual(snapshot(project), copied_before)
            self.assertEqual(snapshot(source), source_before)

            report_args = [
                ARCHIVE, "compare-release", *ROLE_ARGS,
                "--after-target", "locale-review/after-ko.json",
                "--placeholders", "named", "--fail-on", "new-or-changed", "--output", "html",
            ]
            run_report = self.documented("report", report_args, "release-review.html")
            # Capture the exact report from the reviewed source before removing
            # that disposable donor, then prove the archive works without it.
            source_args = [sys.executable, "-B", "-m", "l10n_doctor", *report_args[1:]]
            for i, arg in enumerate(source_args):
                if arg.startswith("locale-review/"):
                    source_args[i] = str(project / arg)
            reference = self.run_local(source_args, source)
            self.assertEqual((reference.returncode, reference.stderr), (1, b""))
            shutil.rmtree(source)
            self.assertFalse(source.exists())
            result = self.run_local(run_report, project)
            self.assertEqual((result.returncode, result.stderr), (1, b""))
            self.assertEqual(result.stdout, reference.stdout)
            # Recreate the documented redirection explicitly in the disposable project.
            report_file = project / "release-review.html"
            with report_file.open("xb") as stream:
                stream.write(result.stdout)
            for private in (
                b"locale-review/", b"new_setting", b"subtitle", b"welcome",
                b"{player}", b"\xec\x9d\x8c\xec\x95\x85",
            ):
                self.assertNotIn(private, result.stdout)
            raw_report = self.run_local(run_report[:-1] + ["json"], project)
            self.assertEqual((raw_report.returncode, raw_report.stderr), (1, b""))
            draft = json.loads(raw_report.stdout)
            self.assertEqual((draft["before"]["finding_records"], draft["after"]["finding_records"]), (3, 3))
            self.assertEqual(draft["changes"]["new"]["finding_records"], 2)
            self.assertEqual(draft["changes"]["resolved"]["finding_records"], 2)
            self.assertEqual(draft["changes"]["retained"]["finding_records"], 1)
            self.assertEqual(draft["changes"]["changed_retained_mismatch"], 1)
            self.assertEqual(draft["previously_checked"]["now_skipped_unsupported"], 1)
            self.assertEqual(draft["gate"]["finding_records"], 3)

            inspect = self.documented("inspect", [
                ARCHIVE, "check", "--format", "json",
                "--base", "locale-review/after-en.json",
                "--target", "locale-review/after-ko.json", "--placeholders", "named",
                "--show-placeholder-coverage", "--output", "text",
            ])
            result = self.run_local(inspect, project)
            self.assertEqual((result.returncode, result.stderr), (1, b""))
            for line in (
                b'missing_key "new_setting"', b'empty_translation "subtitle"',
                b'placeholder_mismatch "welcome"', b'skipped_unsupported "hint"',
            ):
                self.assertIn(line, result.stdout)

            fix_args = [
                ARCHIVE, "compare-release", *ROLE_ARGS,
                "--after-target", "locale-review/after-ko-fixed.json",
                "--placeholders", "named", "--fail-on", "after", "--output", "json",
            ]
            fixed = self.documented("fixed", fix_args)
            result = self.run_local(fixed, project)
            self.assertEqual((result.returncode, result.stderr), (0, b""))
            clean = json.loads(result.stdout)
            self.assertEqual((clean["before"]["finding_records"], clean["after"]["finding_records"]), (3, 0))
            self.assertEqual(clean["after"]["placeholder_coverage"], {
                "shared_keys": 6, "checked": 6, "skipped_unsupported": 0,
                "skipped_empty_translation": 0, "not_checked_disabled": 0,
            })
            self.assertEqual(clean["changes"]["resolved"]["finding_records"], 3)
            self.assertEqual(clean["gate"]["finding_records"], 0)
            final = snapshot(project)
            self.assertEqual(set(final) - set(copied_before), {"release-review.html"})
            self.assertEqual({key: final[key] for key in copied_before}, copied_before)


if __name__ == "__main__":
    unittest.main()
