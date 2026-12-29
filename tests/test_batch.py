"""Black-box compact multi-target coverage through the actual module command."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
CODES = ("missing_key", "extra_key", "empty_translation", "placeholder_mismatch")
COVERAGE = (
    "shared_keys", "checked", "skipped_unsupported",
    "skipped_empty_translation", "not_checked_disabled",
)


def findings(values):
    return dict(zip(CODES, values))


def coverage(values):
    return dict(zip(COVERAGE, values))


def xml_catalog(data):
    # Original simple plain-text Android fixtures, matching the supported
    # reader's narrow resource subset.
    def escape(value):
        return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    return ("<resources>" + "".join(
        f'<string name="{key}">{escape(value)}</string>' for key, value in data.items()
    ) + "</resources>").encode("utf-8")


class BatchContract(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="l10n batch & synthetic ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.base = self.root / "secret base.json"
        self.a = self.root / "secret target ko.json"
        self.b = self.root / "secret target ja.json"
        self.c = self.root / "secret ignored.json"
        for path in (self.base, self.a, self.b, self.c):
            path.write_bytes(b"{}")

    def write(self, path, data, fmt="json"):
        path.write_bytes(
            json.dumps(data, ensure_ascii=False).encode("utf-8")
            if fmt == "json" else xml_catalog(data)
        )

    def snapshot(self):
        return {
            p.relative_to(self.root).as_posix(): (
                p.read_bytes() if p.is_file() else None,
                p.stat().st_mode, p.stat().st_mtime_ns, p.stat().st_ino,
            )
            for p in self.root.rglob("*")
        }

    def args(self, targets, placeholders="none", output="json", fmt="json"):
        args = ["check-many", "--format", fmt, "--base", str(self.base)]
        for label, path in targets:
            args += ["--target", label, str(path)]
        if placeholders is not None:
            args += ["--placeholders", placeholders]
        if output is not None:
            args += ["--output", output]
        return args

    def run_raw(self, args, stdout=subprocess.PIPE):
        return subprocess.run(
            [sys.executable, "-B", "-m", "l10n_doctor", *args],
            cwd=REPO, stdout=stdout, stderr=subprocess.PIPE, timeout=45,
        )

    def run_batch(self, targets, placeholders="none", output="json", fmt="json"):
        return self.run_raw(self.args(targets, placeholders, output, fmt))

    def report(self, result, status):
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertEqual(result.stderr, b"")
        r = json.loads(result.stdout)
        self.assertEqual(
            list(r),
            ["batch_schema_version", "status", "format", "placeholder_mode",
             "base_keys", "target_count", "summary", "targets"],
        )
        self.assertEqual(r["batch_schema_version"], 1)
        self.assertEqual(r["status"], "clean" if status == 0 else "findings")
        self.assertEqual(r["target_count"], len(r["targets"]))
        self.assertEqual(
            [x["label"] for x in r["targets"]],
            sorted(x["label"] for x in r["targets"]),
        )
        for row in r["targets"]:
            self.assertEqual(
                set(row),
                {"label", "status", "target_keys", "finding_records",
                 "finding_counts", "placeholder_coverage"},
            )
            counts = row["placeholder_coverage"]
            self.assertEqual(counts["shared_keys"], sum(counts[k] for k in COVERAGE[1:]))
            self.assertEqual(row["finding_records"], sum(row["finding_counts"].values()))
        summary = r["summary"]
        self.assertEqual(summary["finding_records"], sum(x["finding_records"] for x in r["targets"]))
        self.assertEqual(summary["target_keys"], sum(x["target_keys"] for x in r["targets"]))
        for key in CODES:
            self.assertEqual(
                summary["finding_counts"][key], sum(x["finding_counts"][key] for x in r["targets"])
            )
        for key in COVERAGE:
            self.assertEqual(
                summary["placeholder_coverage"][key],
                sum(x["placeholder_coverage"][key] for x in r["targets"]),
            )
        return r

    def invalid(self, args, private=()):
        before = self.snapshot()
        result = self.run_raw(args)
        self.assertEqual(result.returncode, 2, result)
        self.assertEqual(result.stdout, b"")
        self.assertTrue(result.stderr)
        for token in private:
            self.assertNotIn(token.encode("utf-8"), result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)
        self.assertEqual(self.snapshot(), before)
        return result

    def named_fixtures(self):
        base = {
            "private_missing": "PRIVATE source sentence",
            "private_blank": "required {secret}",
            "private_match": "{secret} {secret}",
            "private_mismatch": "{private_count}",
            "private_unsupported": "{count, plural, one {item}}",
            "private_plain": "Hello",
            "private_empty": "",
        }
        target = {
            "private_blank": "\u2003\t",
            "private_match": "{secret} {secret}",
            "private_mismatch": "{different}",
            "private_unsupported": "{different}",
            "private_plain": "Salut {broken",
            "private_empty": " ",
            "private_extra": "PRIVATE extra sentence",
        }
        self.write(self.base, base)
        self.write(self.a, target)
        self.write(self.b, base)
        return base, target

    def test_actual_named_counts_partition_and_no_sensitive_data(self):
        self.named_fixtures()
        before = self.snapshot()
        result = self.run_batch([("ko-KR", self.a), ("ja-JP", self.b)], "named")
        r = self.report(result, 1)
        self.assertEqual((r["base_keys"], r["format"], r["placeholder_mode"]), (7, "json", "named"))
        self.assertEqual(r["targets"], [
            {"label": "ja-JP", "status": "clean", "target_keys": 7,
             "finding_records": 0, "finding_counts": findings((0, 0, 0, 0)),
             "placeholder_coverage": coverage((7, 6, 1, 0, 0))},
            {"label": "ko-KR", "status": "findings", "target_keys": 7,
             "finding_records": 4, "finding_counts": findings((1, 1, 1, 1)),
             "placeholder_coverage": coverage((6, 3, 2, 1, 0))},
        ])
        self.assertEqual(r["summary"], {
            "clean_targets": 1, "finding_targets": 1, "target_keys": 14,
            "finding_records": 4, "finding_counts": findings((1, 1, 1, 1)),
            "placeholder_coverage": coverage((13, 9, 3, 1, 0)),
        })
        for secret in (b"PRIVATE", b"private_", b"{secret}", b"{different}", b"secret base", b"secret target"):
            self.assertNotIn(secret, result.stdout)
        text = self.run_batch([("ko-KR", self.a), ("ja-JP", self.b)], "named", "text")
        self.assertEqual(text.returncode, 1)
        self.assertEqual(text.stderr, b"")
        self.assertIn(b"Counts sum per target comparison, not unique resource keys.", text.stdout)
        self.assertIn(b"checked", text.stdout)
        self.assertEqual(sum(line.startswith(b"- ") for line in text.stdout.splitlines()), 2)
        for secret in (b"PRIVATE", b"private_", b"{secret}", b"{different}", b"secret base", b"secret target"):
            self.assertNotIn(secret, text.stdout)
        self.assertEqual(self.snapshot(), before)

    def test_default_placeholder_none_and_disabled_partition(self):
        self.named_fixtures()
        actual = self.run_batch([("ko", self.a), ("ja", self.b)], None)
        r = self.report(actual, 1)
        self.assertEqual(r["placeholder_mode"], "none")
        self.assertEqual(r["targets"][0]["placeholder_coverage"], coverage((7, 0, 0, 0, 7)))
        self.assertEqual(r["targets"][1]["placeholder_coverage"], coverage((6, 0, 0, 1, 5)))
        self.assertEqual(r["summary"]["finding_counts"], findings((1, 1, 1, 0)))
        text_default = self.run_batch([("ja", self.b)], None, None)
        self.assertEqual(text_default.returncode, 0)
        self.assertTrue(text_default.stdout.startswith(b"Toris L10n Doctor batch: clean"))

    def test_actual_printf_and_android_policy_match(self):
        base = {"a": "%s %d", "b": "%1$s", "c": "50% sale", "d": "%s", "e": "plain & text"}
        target = {"a": "%2$d %1$s", "b": "%1$d", "c": "%s", "d": "", "e": "%1$s %d"}
        for fmt in ("json", "android"):
            with self.subTest(fmt=fmt):
                self.write(self.base, base, fmt)
                self.write(self.a, target, fmt)
                self.write(self.b, base, fmt)
                r = self.report(self.run_batch([("ko", self.a), ("ja", self.b)], "printf", fmt=fmt), 1)
                self.assertEqual(r["format"], fmt)
                self.assertEqual(r["targets"][1]["finding_counts"], findings((0, 0, 1, 1)))
                self.assertEqual(r["targets"][1]["placeholder_coverage"], coverage((5, 2, 2, 1, 0)))
                self.assertEqual(r["targets"][0]["finding_records"], 0)
                self.assertEqual(r["targets"][0]["placeholder_coverage"], coverage((5, 4, 1, 0, 0)))

    def test_empty_catalogs_and_repeated_explicit_target_path(self):
        r = self.report(self.run_batch([("b", self.a), ("a", self.b)], "named"), 0)
        self.assertEqual(r["summary"]["placeholder_coverage"], coverage((0, 0, 0, 0, 0)))
        self.named_fixtures()
        r = self.report(self.run_batch([("b", self.a), ("a", self.a)], "named"), 1)
        self.assertEqual(r["summary"]["finding_counts"], findings((2, 2, 2, 2)))
        self.assertEqual(r["summary"]["placeholder_coverage"], coverage((12, 6, 4, 2, 0)))
        self.assertEqual(r["summary"]["target_keys"], 14)

    def test_reordered_labels_and_catalog_keys_byte_identical_json_and_text(self):
        base, target = self.named_fixtures()
        for output in ("json", "text"):
            with self.subTest(output=output):
                original = self.run_batch([("Z-ja", self.b), ("a-ko", self.a)], "named", output)
                self.write(self.base, dict(reversed(list(base.items()))))
                self.write(self.a, dict(reversed(list(target.items()))))
                self.write(self.b, dict(reversed(list(base.items()))))
                reordered = self.run_batch([("a-ko", self.a), ("Z-ja", self.b)], "named", output)
                self.assertEqual(
                    (original.returncode, original.stdout, original.stderr),
                    (reordered.returncode, reordered.stdout, reordered.stderr),
                )

    def test_label_and_target_count_boundaries(self):
        longest = "Z" + "_a" * 31 + "-"
        self.assertEqual(len(longest), 64)
        r = self.report(self.run_batch([("a", self.a), (longest, self.b)]), 0)
        self.assertEqual([x["label"] for x in r["targets"]], [longest, "a"])
        targets = [(f"T{i:02}", self.a) for i in range(64)]
        r = self.report(self.run_batch(targets), 0)
        self.assertEqual((r["target_count"], r["summary"]["clean_targets"]), (64, 64))
        self.invalid(self.args(targets + [("PRIVATE_OVER_LIMIT", self.a)]), ("PRIVATE_OVER_LIMIT",))

    def test_invalid_labels_casefold_duplicates_and_explicit_safe_errors(self):
        for label in ("", "_start", "-start", "with space", "path/name", "dot.name", "한국", "a\nPRIVATE_LABEL", "L" * 65):
            with self.subTest(label=label):
                self.invalid(self.args([(label, self.a)]), (label,) if label else ())
        duplicate = self.invalid(self.args([("ko-KR", self.a), ("KO-kr", self.b)]), ("ko-KR", "KO-kr"))
        self.assertIn(b"unique ignoring ASCII case", duplicate.stderr)

    def test_duplicate_single_options_and_unknown_batch_arguments(self):
        valid = self.args([("ko", self.a)])
        for flags, private in (
            (["--base", "PRIVATE_PATH"], ("PRIVATE_PATH",)),
            (["--format", "android"], ()),
            (["--placeholders", "named"], ()),
            (["--output", "text"], ()),
            (["--unknown", "PRIVATE_ARG"], ("PRIVATE_ARG",)),
            (["--show-placeholder-coverage"], ()),
            (["--tar", "PRIVATE_LABEL", str(self.b)], ("PRIVATE_LABEL",)),
        ):
            with self.subTest(flags=flags):
                self.invalid(valid + flags, private)
        self.invalid(["check-many", "--format", "PRIVATE_FORMAT", "--base", str(self.base),
                      "--target", "ko", str(self.a)], ("PRIVATE_FORMAT", str(self.base)))
        self.invalid(["check-many", "--format", "json", "--base", "", "--target", "ko", str(self.a)])
        self.invalid(self.args([("ko", "")]))
        self.invalid(["check-many", "--format", "json", "--base", str(self.base)])
        self.invalid(["check-many", "--format", "json", "--base", str(self.base), "--target", "ko"])

    def test_atomic_invalid_late_target_and_base_no_path_echo(self):
        self.named_fixtures()
        for output in ("json", "text"):
            for raw in (
                b'{"private":"x","private":"y"}',
                b'{"private":42}',
                b'{"private":"\\ud800"}',
                b'\xef\xbb\xbf{}',
                b"PRIVATE_MALFORMED_COPY",
            ):
                self.b.write_bytes(raw)
                with self.subTest(output=output, raw=raw):
                    result = self.invalid(
                        self.args([("a-valid", self.a), ("z-bad", self.b)], "named", output),
                        (str(self.base), str(self.a), str(self.b), "PRIVATE_MALFORMED_COPY"),
                    )
                    self.assertIn(b"target z-bad catalog:", result.stderr)
            self.base.write_bytes(b"PRIVATE_MALFORMED_COPY")
            result = self.invalid(self.args([("ko", self.a)], "named", output), (str(self.base), "PRIVATE_MALFORMED_COPY"))
            self.assertIn(b"base catalog:", result.stderr)
            self.named_fixtures()

    def test_invalid_android_target_after_valid_target_atomic(self):
        self.write(self.base, {"hello": "%s"}, "android")
        self.write(self.a, {"hello": "%s"}, "android")
        self.b.write_bytes(b'<resources><string-array name="SECRET"><item>x</item></string-array></resources>')
        result = self.invalid(
            self.args([("a-good", self.a), ("z-unsupported", self.b)], "printf", fmt="android"),
            (str(self.b), "SECRET"),
        )
        self.assertIn(b"target z-unsupported catalog:", result.stderr)

    def test_missing_directory_and_byte_limit_input_refused(self):
        self.b.unlink()
        self.invalid(self.args([("ko", self.a), ("z", self.b)]), (str(self.b),))
        self.invalid(self.args([("ko", self.root)]), (str(self.root),))
        self.b.write_bytes(b"{}" + b" " * (4 * 1024 * 1024 - 1))
        self.invalid(self.args([("ko", self.a), ("z", self.b)]), (str(self.b),))

    def test_actual_open_audit_reference_once_each_target_once_and_no_discovery(self):
        self.named_fixtures()
        self.c.write_bytes(b"unrequested malformed data")
        before = self.snapshot()
        args = self.args([("ko", self.a), ("ja", self.b)], "named")
        # Enter the real __main__ and count returned streams and actual
        # bounded reads, not raw audit event multiplicity. CPython 3.9's
        # pathlib uses io.open with a custom os.open opener, so a single
        # stream emits two audit events. Keep auditing any watched path
        # accessed outside our real Path.open wrapper as an unexpected open.
        snippet = r"""
import json, os, runpy, sys
from pathlib import Path
arguments = json.loads(sys.argv[1])
watched = json.loads(sys.argv[2])
reverse = {path: label for label, path in watched.items()}
counts = {label: {"attempts": 0, "streams": 0, "reads": [], "closed": 0,
                  "audited": False, "unwrapped": 0} for label in watched}
active = None
original_open = Path.open
class ObservedStream:
    def __init__(self, stream, label):
        self.stream = stream
        self.label = label
    def __enter__(self):
        self.stream.__enter__()
        return self
    def __exit__(self, *args):
        try:
            return self.stream.__exit__(*args)
        finally:
            counts[self.label]["closed"] += int(self.stream.closed)
    def __getattr__(self, name):
        return getattr(self.stream, name)
    def read(self, *args, **kwargs):
        result = self.stream.read(*args, **kwargs)
        counts[self.label]["reads"].append([list(args), kwargs, len(result)])
        return result

def open_observed(path, *args, **kwargs):
    global active
    label = reverse.get(os.fsdecode(path))
    if label is None:
        return original_open(path, *args, **kwargs)
    counts[label]["attempts"] += 1
    assert active is None
    active = label
    try:
        stream = original_open(path, *args, **kwargs)
    finally:
        active = None
    counts[label]["streams"] += 1
    return ObservedStream(stream, label)

def observe(event, values):
    if event == "open" and not isinstance(values[0], int):
        label = reverse.get(os.fsdecode(values[0]))
        if label is not None:
            counts[label]["audited"] = True
            if active != label:
                counts[label]["unwrapped"] += 1
Path.open = open_observed
sys.addaudithook(observe)
sys.argv = ["l10n_doctor"] + arguments
try:
    runpy.run_module("l10n_doctor", run_name="__main__")
except SystemExit:
    print("actual-read-counts: " + json.dumps(counts), file=sys.stderr)
    raise
"""
        watch = {"base": str(self.base), "a": str(self.a), "b": str(self.b), "unused": str(self.c)}
        result = subprocess.run(
            [sys.executable, "-B", "-c", snippet, json.dumps(args), json.dumps(watch)],
            cwd=REPO, capture_output=True, timeout=45,
        )
        self.assertEqual(result.returncode, 1, result)
        self.assertEqual(json.loads(result.stdout)["status"], "findings")
        line = result.stderr.decode("utf-8").strip()
        self.assertTrue(line.startswith("actual-read-counts: "), line)
        idle = {"attempts": 0, "streams": 0, "reads": [], "closed": 0,
                "audited": False, "unwrapped": 0}
        expected = {label: {"attempts": 1, "streams": 1,
                            "reads": [[[4 * 1024 * 1024 + 1], {}, Path(path).stat().st_size]],
                            "closed": 1, "audited": True, "unwrapped": 0}
                    for label, path in watch.items() if label != "unused"}
        expected["unused"] = idle
        self.assertEqual(json.loads(line.split(": ", 1)[1]), expected)
        self.assertEqual(self.snapshot(), before)
        # Validate rejected arguments before any catalog I/O.
        rejected = self.args([("ko", self.a), ("KO", self.b)], "named")
        result = subprocess.run(
            [sys.executable, "-B", "-c", snippet, json.dumps(rejected), json.dumps(watch)],
            cwd=REPO, capture_output=True, timeout=45,
        )
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b"")
        line = result.stderr.decode("utf-8").splitlines()[-1]
        self.assertTrue(line.startswith("actual-read-counts: "), line)
        self.assertEqual(json.loads(line.split(": ", 1)[1]), dict.fromkeys(watch, idle))
        self.assertEqual(self.snapshot(), before)

    def test_summary_matches_each_actual_pair_with_coverage(self):
        self.named_fixtures()
        for mode in ("none", "named", "printf"):
            with self.subTest(mode=mode):
                r = self.report(self.run_batch([("ko", self.a), ("ja", self.b)], mode), 1)
                for label, path in (("ko", self.a), ("ja", self.b)):
                    row = next(x for x in r["targets"] if x["label"] == label)
                    pair = self.run_raw(["check", "--format", "json", "--base", str(self.base),
                                         "--target", str(path), "--placeholders", mode,
                                         "--show-placeholder-coverage", "--output", "json"])
                    detailed = json.loads(pair.stdout)
                    c = detailed["placeholder_coverage"]
                    self.assertEqual(row["status"], detailed["status"])
                    self.assertEqual(row["target_keys"], detailed["target_keys"])
                    self.assertEqual(row["finding_records"], len(detailed["findings"]))
                    self.assertEqual(row["finding_counts"], {
                        code: sum(item["code"] == code for item in detailed["findings"]) for code in CODES
                    })
                    self.assertEqual(row["placeholder_coverage"], coverage((
                        c["shared_keys"], len(c["checked_keys"]), len(c["skipped_unsupported"]),
                        len(c["skipped_empty_translation_keys"]), len(c["not_checked_disabled_keys"]),
                    )))

    def test_large_catalog_summary_is_compact_without_key_lists(self):
        keys = {f"secret_resource_{i:04}": "Hello {name}" for i in range(2000)}
        self.write(self.base, keys)
        self.write(self.a, {k: "" for k in keys})
        self.write(self.b, {})
        batch = self.run_batch([("a", self.a), ("b", self.b)], "named")
        r = self.report(batch, 1)
        self.assertEqual(r["summary"]["finding_counts"], findings((2000, 0, 2000, 0)))
        self.assertNotIn(b"secret_resource_", batch.stdout)
        pair = self.run_raw(["check", "--format", "json", "--base", str(self.base),
                             "--target", str(self.a), "--placeholders", "named",
                             "--show-placeholder-coverage", "--output", "json"])
        self.assertEqual(pair.returncode, 1)
        self.assertLess(len(batch.stdout) * 30, len(pair.stdout))

    def test_documented_example_and_help(self):
        result = self.run_raw(["check-many", "--format", "json", "--base", "examples/en.json",
                               "--target", "ko-before", "examples/ko.json",
                               "--target", "ko-after", "examples/ko-fixed.json",
                               "--placeholders", "named", "--output", "json"])
        r = self.report(result, 1)
        self.assertEqual((r["summary"]["clean_targets"], r["summary"]["finding_targets"]), (1, 1))
        self.assertEqual(r["summary"]["finding_counts"], findings((1, 1, 1, 1)))
        help_result = self.run_raw(["check-many", "--help"])
        self.assertEqual(help_result.returncode, 0)
        self.assertEqual(help_result.stderr, b"")
        self.assertIn(b"repeat 1-64", help_result.stdout)
        for token in ("-h", "--help", "--h", "--he", "--hel"):
            with self.subTest(root_help=token):
                result = self.run_raw([token])
                self.assertEqual(result.returncode, 0)
                self.assertEqual(result.stderr, b"")
                self.assertIn(b"check-many", result.stdout)

    def test_leading_literal_subcommand_and_legacy_check_usage(self):
        args = self.args([("ko", self.a)])
        direct = self.run_raw(args)
        literal = self.run_raw(["--", *args])
        self.assertEqual(
            (direct.returncode, direct.stdout, direct.stderr),
            (literal.returncode, literal.stdout, literal.stderr),
        )
        self.invalid(["--", "check-many", "PRIVATE_ARG"], ("PRIVATE_ARG",))
        legacy = self.run_raw(["check", "--format", "json", "--base", str(self.base),
                               "--target", str(self.a), "--unknown"])
        self.assertEqual(legacy.returncode, 2)
        self.assertEqual(legacy.stdout, b"")
        self.assertIn(b"{check} ...", legacy.stderr)
        self.assertNotIn(b"check-many", legacy.stderr)

    def test_root_invalid_legacy_flags_keep_original_parser(self):
        core = ["check", "--format", "json", "--base", str(self.base),
                "--target", str(self.a), "--output", "json"]
        for prefix in (["--unknown"], ["-Q"], ["--unknown", "--"], ["-Q", "--"],
                       ["--unknown=check-many"], ["--unknown", "-Q"]):
            with self.subTest(prefix=prefix):
                result = self.run_raw([*prefix, *core])
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")
                self.assertIn(b"{check} ...", result.stderr)
                self.assertNotIn(b"{check,check-many}", result.stderr)
        # Even malformed root calls and root help followed by a legacy
        # command stay on the original parser. A command-like path is data.
        for args in ([], ["not-a-command", "check"], ["--unknown"],
                     ["--help", "check"], ["--unknown", "--help", "check"]):
            with self.subTest(args=args):
                result = self.run_raw(args)
                self.assertIn(b"{check}", result.stdout + result.stderr)
                self.assertNotIn(b"{check,check-many}", result.stdout + result.stderr)
        for prefix in (["--unknown"], ["-Q"], ["--unknown", "--"], ["-Q", "--"]):
            with self.subTest(batch_prefix=prefix):
                result = self.run_raw([*prefix, "check-many", "--format", "json",
                                       "--base", "PRIVATE_BASE_FILE", "--target", "PRIVATE_LABEL",
                                       "PRIVATE_TARGET_FILE", "--output", "json"])
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")
                for private in (b"PRIVATE_BASE_FILE", b"PRIVATE_LABEL", b"PRIVATE_TARGET_FILE"):
                    self.assertNotIn(private, result.stderr)
        result = self.run_raw([*core, "--target", "check-many"])
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b"")
        self.assertIn(b"error: target catalog:", result.stderr)
        self.assertNotIn(b"invalid check-many arguments", result.stderr)

    def test_output_failure_no_traceback(self):
        read_fd, write_fd = os.pipe()
        os.close(read_fd)
        with os.fdopen(write_fd, "wb", buffering=0) as destination:
            result = self.run_raw(self.args([("ko", self.a)]), stdout=destination)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(b"error: unable to write report", result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)
        self.assertNotIn(b"Exception ignored", result.stderr)


if __name__ == "__main__":
    unittest.main()
