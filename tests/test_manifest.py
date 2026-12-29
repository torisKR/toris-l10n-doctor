"""Actual CLI contract for a reusable, explicit release manifest."""

import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = (b"PRIVATE_PATH", b"PRIVATE_LABEL", b"PRIVATE_KEY", b"PRIVATE_COPY")


class ManifestContract(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="l10n-manifest-fixtures-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.project = self.root / "PRIVATE_PATH project"
        self.project.mkdir()
        self.config = self.project / "PRIVATE_PATH manifest.json"
        self.base = self.project / "PRIVATE_PATH base.json"
        self.target = self.project / "PRIVATE_PATH target.json"
        self.other = self.project / "PRIVATE_PATH other.json"
        self.nested = self.project / "nested locale"
        self.nested.mkdir()
        self.localized = self.nested / "번역.json"
        self.outside = self.root / "PRIVATE_PATH outside.json"
        for path in (self.base, self.target, self.other, self.localized, self.outside):
            path.write_text('{"PRIVATE_KEY":"PRIVATE_COPY {x}"}', encoding="utf-8")
        self.doc = {
            "schema_version": 1, "format": "json", "base": self.base.name,
            "targets": [{"label": "ko", "path": self.target.name},
                        {"label": "ja", "path": "nested locale/번역.json"}],
            "placeholders": "named",
        }
        self.write()

    def write(self, doc=None):
        self.config.write_bytes(json.dumps(self.doc if doc is None else doc,
                                          ensure_ascii=True).encode("ascii"))

    def snapshot(self):
        return {str(p.relative_to(self.root)): (p.lstat().st_mode, p.lstat().st_mtime_ns,
                p.read_bytes() if p.is_file() and not p.is_symlink() else None)
                for p in self.root.rglob("*")}

    def run_raw(self, args, cwd=ROOT, stdout=subprocess.PIPE):
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        return subprocess.run([sys.executable, "-B", "-m", "l10n_doctor", *map(str, args)],
                              cwd=cwd, env=env, stdout=stdout, stderr=subprocess.PIPE, timeout=30)

    def run_manifest(self, output="json", cwd=ROOT):
        args = ["check-manifest", self.config]
        if output is not None:
            args.extend(("--output", output))
        return self.run_raw(args, cwd=cwd)

    def direct(self, doc=None, output="json"):
        doc = self.doc if doc is None else doc
        args = ["check-many", "--format", doc["format"], "--base", self.project / doc["base"]]
        for row in doc["targets"]:
            args += ["--target", row["label"], self.project / row["path"]]
        if "placeholders" in doc:
            args += ["--placeholders", doc["placeholders"]]
        if output is not None:
            args += ["--output", output]
        return self.run_raw(args)

    def observed(self, result):
        return result.returncode, result.stdout, result.stderr

    def assert_refused(self, result):
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertTrue(result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)
        for token in PRIVATE:
            self.assertNotIn(token, result.stderr)

    def assert_equivalent(self, output="json", cwd=ROOT, status=0):
        before = self.snapshot()
        result = self.run_manifest(output, cwd=cwd)
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertEqual(result.stderr, b"")
        self.assertEqual(self.observed(result), self.observed(self.direct(output=output)))
        for token in PRIVATE:
            self.assertNotIn(token, result.stdout)
        self.assertEqual(self.snapshot(), before)
        return result

    def test_real_json_and_manifest_parent_not_cwd(self):
        self.assert_equivalent(cwd=self.root)
        self.assert_equivalent(output=None, cwd=self.root)
        self.target.write_text('{"PRIVATE_KEY":"PRIVATE_COPY {y}","extra":"a"}', encoding="utf-8")
        result = json.loads(self.assert_equivalent(status=1).stdout)
        self.assertEqual(result["summary"]["finding_counts"]["placeholder_mismatch"], 1)
        self.assertEqual(result["summary"]["finding_counts"]["extra_key"], 1)
        self.assertEqual([row["label"] for row in result["targets"]], ["ja", "ko"])
        self.assert_equivalent(output="text", status=1)

    def test_android_all_modes_and_default_same_as_direct(self):
        self.doc["format"] = "android"
        for p, text in ((self.base, "PRIVATE_COPY %1$s"), (self.target, "PRIVATE_COPY %1$d"),
                        (self.localized, "PRIVATE_COPY %1$s")):
            p.write_text(f'<resources><string name="PRIVATE_KEY">{text}</string></resources>', encoding="utf-8")
        for policy, status in (("printf", 1), ("named", 0), ("none", 0)):
            self.doc["placeholders"] = policy
            self.write()
            self.assert_equivalent(status=status)
        del self.doc["placeholders"]
        self.write()
        self.assert_equivalent()

    def test_order_and_duplicate_path_logical_counts(self):
        self.doc["targets"].append({"label": "ko2", "path": self.target.name})
        self.write()
        expected = self.assert_equivalent().stdout
        reversed_doc = dict(reversed(list(self.doc.items())))
        reversed_doc["targets"] = [dict(reversed(list(row.items()))) for row in reversed(self.doc["targets"])]
        self.write(reversed_doc)
        self.assertEqual(self.run_manifest().stdout, expected)
        r = json.loads(expected)
        self.assertEqual(r["target_count"], 3)
        self.assertEqual(r["summary"]["target_keys"], 3)

    def test_manifest_schema_and_target_shape_refusals(self):
        bad = [None, [], {}, {**self.doc, "PRIVATE_KEY": "PRIVATE_COPY"}]
        for key in ("base", "targets", "format", "schema_version"):
            d = copy.deepcopy(self.doc)
            del d[key]
            bad.append(d)
        for value in (True, False, 0, 2, 1.0, "1", None):
            bad.append({**self.doc, "schema_version": value})
        for key, values in (("format", [True, {}, "PRIVATE_COPY", "xml"]),
                            ("placeholders", [None, [], "PRIVATE_COPY"]),
                            ("base", [None, [], False, ""]),
                            ("targets", [[], {}, True, [None], [{}], [{"label": "ok"}],
                                         [{"label": "ok", "path": self.target.name, "PRIVATE_KEY": 1}],
                                         [{"label": 1, "path": self.target.name}],
                                         [{"label": "ok", "path": False}] ])):
            for value in values:
                bad.append({**self.doc, key: value})
        for d in bad:
            with self.subTest(schema=type(d).__name__):
                self.config.write_bytes(json.dumps(d).encode("ascii"))
                before = self.snapshot()
                self.assert_refused(self.run_manifest())
                self.assertEqual(before, self.snapshot())

    def test_strict_json_duplicate_and_encoding_refusals(self):
        valid = self.config.read_bytes()
        bad = [b"{", b"\xff", b"\xef\xbb\xbf" + valid,
               b'{"schema_version":1,"schema_version":1}',
               b'{"schema_version":1,"schema_version":1,"PRIVATE_KEY":"PRIVATE_COPY"}',
               b'{"schema_version":1,"schema\\u005fversion":1}',
               valid.replace(b'"label": "ko"', b'"label":"ko","label":"PRIVATE_LABEL"'),
               valid.replace(b'"schema_version": 1', b'"schema_version":NaN'),
               valid.replace(b'"schema_version": 1', b'"schema_version":' + b'9' * 8000),
               b"[" * 2000 + b"]" * 2000, valid + b"\x00"]
        for raw in bad:
            self.config.write_bytes(raw)
            before = self.snapshot()
            self.assert_refused(self.run_manifest())
            self.assertEqual(self.snapshot(), before)

    def test_bound_exact_128_kib_and_oversize(self):
        raw = self.config.read_bytes()
        raw += b" " * (128 * 1024 - len(raw))
        self.config.write_bytes(raw)
        self.assert_equivalent()
        self.config.write_bytes(raw + b" ")
        self.assert_refused(self.run_manifest())

    def test_bounds_and_labels(self):
        self.doc["targets"] = [{"label": "x" * 64 if i == 0 else f"L{i:02}", "path": self.target.name}
                               for i in range(64)]
        self.write()
        self.assertEqual(json.loads(self.assert_equivalent().stdout)["target_count"], 64)
        self.doc["targets"].append({"label": "extra", "path": self.target.name})
        self.write()
        self.assert_refused(self.run_manifest())
        for labels in (("en", "EN"), ("ko", "ko"), ("PRIVATE_LABEL!", "ok"),
                       ("\uac00", "ok"), ("x" * 65, "ok"), ("", "ok"), ("_start", "ok"),
                       ("bad\nlabel", "ok"), ("\ud800", "ok")):
            self.doc["targets"] = [{"label": label, "path": self.target.name} for label in labels]
            self.write()
            self.assert_refused(self.run_manifest())

    def test_nonportable_or_escaping_paths_refused_before_catalog_check(self):
        # The base deliberately has malformed catalog JSON; structural path
        # errors must be found before any detailed batch/catalog processing.
        self.base.write_bytes(b"PRIVATE_COPY")
        bad = ("/PRIVATE_PATH", "../PRIVATE_PATH outside.json", "./PRIVATE_PATH target.json",
               "nested locale/../PRIVATE_PATH target.json", "nested locale//PRIVATE_PATH target.json",
               "C:/PRIVATE_PATH", "C:PRIVATE_PATH", "nested locale\\PRIVATE_PATH", "//host/file",
               "file:secret", "x\x00", "x\n", "x\u202e", "\ud800", "foo.", "foo ",
               "NUL.txt", "nested locale/COM1", "LPT².json", "CONIN$", "foo?", "x" * 1025)
        for path in bad:
            with self.subTest(path=repr(path)):
                self.doc["targets"][1]["path"] = path
                self.write()
                result = self.run_manifest()
                self.assert_refused(result)
                self.assertNotIn(b"base catalog", result.stderr)

    def test_late_invalid_and_missing_inputs_atomic(self):
        self.doc["targets"][1]["label"] = "zz-late"
        self.localized.write_text('{"PRIVATE_KEY":4}', encoding="utf-8")
        self.write()
        for output in ("json", "text"):
            self.assert_refused(self.run_manifest(output))
        self.localized.unlink()
        self.assert_refused(self.run_manifest())
        self.assert_refused(self.run_raw(["check-manifest", self.root / "PRIVATE_PATH missing.json"]))
        self.assert_refused(self.run_raw(["check-manifest", self.project]))

    def test_symlink_to_inside_allowed_escape_and_manifest_leaf_refused(self):
        link = self.project / "inside.json"
        escape = self.project / "outside.json"
        manifest_alias = self.project / "alias.json"
        try:
            link.symlink_to(self.target)
            escape.symlink_to(self.outside)
            manifest_alias.symlink_to(self.config)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f"symlink creation unavailable: {type(exc).__name__}")
        self.doc["targets"][0]["path"] = "inside.json"
        self.write()
        self.assert_equivalent()
        self.doc["targets"][0]["path"] = "outside.json"
        self.write()
        self.assert_refused(self.run_manifest())
        self.assert_refused(self.run_raw(["check-manifest", manifest_alias]))

    @unittest.skipUnless(hasattr(os, "mkfifo"), "FIFO unavailable")
    def test_fifo_manifest_and_catalog_no_wait(self):
        fifo = self.project / "fifo.json"
        os.mkfifo(fifo)
        self.assert_refused(self.run_raw(["check-manifest", fifo]))
        self.doc["targets"][0]["path"] = fifo.name
        self.write()
        self.assert_refused(self.run_manifest())

    def test_actual_audit_manifest_base_target_reads_only(self):
        # A raw audit event is not an actual stream: Python 3.9 pathlib
        # emits two events for io.open and its nested os.open opener.
        # Observe real logical opens, returned streams, bounded reads and
        # closes for both the manifest's os.open/fdopen and catalog Path.open.
        # Retain audit detection of any unwrapped or unrequested file open.
        script = r"""
import os, runpy, sys, json
from pathlib import Path
root = os.path.normcase(os.path.abspath(sys.argv[1]))
watched = json.loads(sys.argv[2])
reverse = {os.path.normcase(os.path.abspath(path)): label for label, path in watched.items()}
counts = {label: {"attempts": 0, "streams": 0, "reads": [], "closed": 0,
                  "audited": False, "unwrapped": 0} for label in watched}
order = []
extra_opens = []
active = None
fd_labels = {}
original_path_open = Path.open
original_os_open = os.open
original_fdopen = os.fdopen

def key(path):
    if isinstance(path, int):
        return None
    return os.path.normcase(os.path.abspath(os.fsdecode(path)))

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

def start(label):
    global active
    assert active is None
    counts[label]["attempts"] += 1
    order.append(label)
    active = label

def returned(stream, label):
    counts[label]["streams"] += 1
    return ObservedStream(stream, label)

def path_open(path, *args, **kwargs):
    global active
    label = reverse.get(key(path))
    if label is None:
        return original_path_open(path, *args, **kwargs)
    start(label)
    try:
        stream = original_path_open(path, *args, **kwargs)
    finally:
        active = None
    return returned(stream, label)

def os_open(path, *args, **kwargs):
    global active
    label = reverse.get(key(path))
    # A nested opener belongs to the surrounding logical Path.open call.
    if label is None or active == label:
        return original_os_open(path, *args, **kwargs)
    start(label)
    try:
        fd = original_os_open(path, *args, **kwargs)
    finally:
        active = None
    fd_labels[fd] = label
    return fd

def fd_open(fd, *args, **kwargs):
    label = fd_labels.pop(fd, None)
    stream = original_fdopen(fd, *args, **kwargs)
    return stream if label is None else returned(stream, label)

def audit(event, args):
    if event == "open":
        path = key(args[0])
        label = reverse.get(path)
        if label is not None:
            counts[label]["audited"] = True
            if active != label:
                counts[label]["unwrapped"] += 1
        elif path is not None and path.startswith(root + os.sep):
            extra_opens.append(path)
Path.open = path_open
os.open = os_open
os.fdopen = fd_open
sys.addaudithook(audit)
sys.argv = ["l10n_doctor", "check-manifest", sys.argv[3], "--output", "json"]
try:
    runpy.run_module("l10n_doctor", run_name="__main__")
except SystemExit as exc:
    print("manifest-read-counts: " + json.dumps({"files": counts, "order": order,
                "extra_opens": len(extra_opens), "pending_fds": len(fd_labels)}), file=sys.stderr)
    raise
"""
        watched = {"manifest": str(self.config), "base": str(self.base),
                   "ja": str(self.localized), "ko": str(self.target),
                   "unused": str(self.other), "outside": str(self.outside)}
        idle = {"attempts": 0, "streams": 0, "reads": [], "closed": 0,
                "audited": False, "unwrapped": 0}

        def verify(status, selected):
            before = self.snapshot()
            result = subprocess.run(
                [sys.executable, "-B", "-c", script, str(self.project),
                 json.dumps(watched), str(self.config)], cwd=ROOT, capture_output=True, timeout=30,
            )
            self.assertEqual(result.returncode, status, result.stderr)
            if status == 0:
                self.assertEqual(json.loads(result.stdout)["status"], "clean")
            else:
                self.assertEqual(result.stdout, b"")
            line = result.stderr.decode("utf-8").splitlines()[-1]
            self.assertTrue(line.startswith("manifest-read-counts: "), line)
            expected = dict.fromkeys(watched, idle)
            for label in selected:
                limit = 128 * 1024 if label == "manifest" else 4 * 1024 * 1024
                expected[label] = {"attempts": 1, "streams": 1,
                                   "reads": [[[limit + 1], {}, Path(watched[label]).stat().st_size]],
                                   "closed": 1, "audited": True, "unwrapped": 0}
            self.assertEqual(json.loads(line.split(": ", 1)[1]), {
                "files": expected, "order": selected, "extra_opens": 0, "pending_fds": 0,
            })
            self.assertEqual(self.snapshot(), before)

        verify(0, ["manifest", "base", "ja", "ko"])
        # Validate all labels and paths before opening any catalog, including
        # a forbidden late path and an outside link if supported by this OS.
        self.doc["targets"][1]["label"] = "KO"
        self.write()
        verify(2, ["manifest"])
        self.doc["targets"][1]["label"] = "zz-late"
        self.doc["targets"][1]["path"] = "../" + self.outside.name
        self.write()
        verify(2, ["manifest"])
        escape = self.project / "escape.json"
        try:
            escape.symlink_to(self.outside)
        except (OSError, NotImplementedError):
            return  # The ordinary outside path refusal was verified on all OSes.
        self.doc["targets"][1]["path"] = escape.name
        self.write()
        verify(2, ["manifest"])

    def test_bad_args_and_legacy_usage_no_path_echo(self):
        valid = ["check-manifest", str(self.config)]
        for args in ([], ["PRIVATE_PATH unknown"], [str(self.config), "PRIVATE_PATH extra"],
                     [str(self.config), "--output", "PRIVATE_COPY"],
                     [str(self.config), "--output=json", "--output=text"], ["--out", "json", str(self.config)],
                     [str(self.config), "--unknown", "PRIVATE_COPY"], [""], [str(self.config), "--output"]):
            self.assert_refused(self.run_raw(["check-manifest", *args]))
        for prefix in (["--unknown"], ["-Q"], ["--unknown", "--"], ["-Q", "--"]):
            self.assert_refused(self.run_raw([*prefix, *valid, "--output=json"]))
        self.assertEqual(self.observed(self.run_raw(["--", *valid])), self.observed(self.run_raw(valid)))
        self.assertIn(b"check-manifest", self.run_raw(["--help"]).stdout)
        self.assertIn(b"check-manifest", self.run_raw(["check-manifest", "--help"]).stdout)
        for args in (["check", "--unknown"], ["--unknown", "check"], ["check-many", "--unknown"]):
            result = self.run_raw(args)
            self.assertEqual(result.returncode, 2)
            self.assertNotIn(b"check-manifest", result.stderr)

    def test_literal_dash_leading_manifest_and_closed_pipe(self):
        config = self.project / "-PRIVATE_PATH.json"
        config.write_bytes(self.config.read_bytes())
        normal = self.run_manifest()
        literal = self.run_raw(["check-manifest", "--output=json", "--", config.name], cwd=self.project)
        self.assertEqual(self.observed(normal), self.observed(literal))
        read_fd, write_fd = os.pipe()
        os.close(read_fd)
        with os.fdopen(write_fd, "wb", buffering=0) as destination:
            result = self.run_raw(["check-manifest", self.config, "--output=json"], stdout=destination)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(b"error: unable to write report", result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)

    def test_documented_manifests(self):
        for path in ("examples/check-manifest.json", "examples/android/check-manifest.json"):
            result = self.run_raw(["check-manifest", path, "--output", "json"])
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertEqual(result.stderr, b"")
            summary = json.loads(result.stdout)["summary"]
            self.assertEqual(summary["clean_targets"], 1)
            self.assertEqual(summary["finding_targets"], 1)
            self.assertEqual(list(summary["finding_counts"].values()), [1, 1, 1, 1])


if __name__ == "__main__":
    unittest.main()
