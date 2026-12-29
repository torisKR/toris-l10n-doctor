"""Actual count-only release comparison, privacy, policy and refusal contract."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
CODES = ("missing_key", "extra_key", "empty_translation", "placeholder_mismatch")
ROLES = ("before-base", "before-target", "after-base", "after-target")


def counts(*values):
    return {"finding_records": sum(values), "finding_counts": dict(zip(CODES, values))}


class ReleaseCliTest(unittest.TestCase):
    calls = 0

    @classmethod
    def tearDownClass(cls):
        print(f"L10n release tests: {cls.calls} actual CLI subprocesses.")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="l10n-release-private-")
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name).resolve()
        self.paths = [self.directory/("PRIVATE_PATH_" + role) for role in ROLES]

    def files(self, catalogs, fmt="json", reverse=False):
        for path, catalog in zip(self.paths, catalogs):
            items = list(catalog.items())
            if reverse:
                items.reverse()
            if fmt == "json":
                data = json.dumps(dict(items), ensure_ascii=False)
            elif fmt == "android":
                data = "<resources>" + "".join(
                    f'<string name="{key}">{escape(value)}</string>' for key, value in items
                ) + "</resources>"
            else:
                data = "\n".join(json.dumps(k, ensure_ascii=False) + " = " +
                                 json.dumps(v, ensure_ascii=False) + ";" for k, v in items)
            path.write_bytes(data.encode("utf-8"))

    def args(self, fmt="json", mode="named"):
        return (["compare-release", "--format", fmt] +
                [part for role, path in zip(ROLES, self.paths) for part in ("--" + role, str(path))] +
                ["--placeholders", mode])

    def run_cli(self, args):
        type(self).calls += 1
        return subprocess.run([sys.executable, "-B", "-m", "l10n_doctor", *args],
                              cwd=ROOT, capture_output=True, timeout=30)

    def private(self, result):
        out = result.stdout + result.stderr
        for item in (b"PRIVATE_PATH", b"PRIVATE_KEY", b"PRIVATE_COPY",
                     b"PRIVATE_SIGNATURE", b"PRIVATE_ARGUMENT", b"Traceback",
                     str(self.directory).encode("utf-8")):
            self.assertNotIn(item, out)

    def reject(self, args, diagnostic=None, privacy=True):
        result = self.run_cli(args)
        self.assertEqual((2, b""), (result.returncode, result.stdout), result.stderr)
        self.assertTrue(result.stderr)
        if diagnostic is not None:
            self.assertIn(diagnostic, result.stderr)
        if privacy:
            self.private(result)
        return result

    def report(self, args, status):
        before = self.snapshot()
        result = self.run_cli(args + ["--output", "json"])
        self.assertEqual((status, b""), (result.returncode, result.stderr), result.stderr)
        self.private(result)
        self.assertEqual(before, self.snapshot())
        report = json.loads(result.stdout)
        self.assertEqual(1, report["release_schema_version"])
        self.assertEqual(status > 0, report["gate"]["status"] == "findings")
        self.assertEqual(report["after"]["status"],report["status"])
        self.assertEqual(report["before"]["finding_records"],
                         report["changes"]["retained"]["finding_records"]+report["changes"]["resolved"]["finding_records"])
        self.assertEqual(report["after"]["finding_records"],
                         report["changes"]["retained"]["finding_records"]+report["changes"]["new"]["finding_records"])
        p = report["previously_checked"]
        self.assertEqual(p["total"],sum(v for k,v in p.items() if k!="total"))
        for section in ("before","after"):
            cov=report[section]["placeholder_coverage"]
            self.assertEqual(cov["shared_keys"],sum(v for k,v in cov.items() if k!="shared_keys"))
        return report, result.stdout

    def snapshot(self):
        return {p.name:(p.stat().st_mtime_ns,p.read_bytes()) for p in self.directory.iterdir()
                if p.is_file() and not p.is_symlink()}

    def test_actual_equal_total_swap_and_changed_retained_cross_format(self):
        for fmt in ("json","android","apple"):
            with self.subTest(fmt=fmt):
                catalogs=(
                    {"PRIVATE_KEY_m":"{PRIVATE_SIGNATURE_a}", "PRIVATE_KEY_old":"PRIVATE_COPY",
                     "PRIVATE_KEY_new":"x","PRIVATE_KEY_blank":"x","PRIVATE_KEY_ok":"x"},
                    {"PRIVATE_KEY_m":"{PRIVATE_SIGNATURE_b}","PRIVATE_KEY_new":"x",
                     "PRIVATE_KEY_blank":"","PRIVATE_KEY_ok":"x"},
                    {"PRIVATE_KEY_m":"{PRIVATE_SIGNATURE_a}","PRIVATE_KEY_old":"PRIVATE_COPY",
                     "PRIVATE_KEY_new":"x","PRIVATE_KEY_blank":"x","PRIVATE_KEY_ok":"x"},
                    {"PRIVATE_KEY_m":"{PRIVATE_SIGNATURE_c}","PRIVATE_KEY_old":"x",
                     "PRIVATE_KEY_blank":"x","PRIVATE_KEY_ok":""},
                )
                self.files(catalogs,fmt)
                args=self.args(fmt)
                r,_=self.report(args,1)
                self.assertEqual(3,r["before"]["finding_records"])
                self.assertEqual(3,r["after"]["finding_records"])
                self.assertEqual({"new":counts(1,0,1,0),"resolved":counts(1,0,1,0),
                                  "retained":counts(0,0,0,1),
                                  "changed_retained_mismatch":1,"unchanged_retained":0},r["changes"])
                gate,_=self.report(args+["--fail-on","new-or-changed"],1)
                self.assertEqual(counts(1,0,1,1),{k:gate["gate"][k] for k in counts(1,0,1,1)})
                self.assertEqual(r["after"],gate["after"])
                # Neither equal totals nor a changed signature is a severity measure.
                self.assertEqual(r["changes"],gate["changes"])

    def test_retained_backlog_gate_zero_and_explicit_after_default(self):
        self.files(({"PRIVATE_KEY_a":"x"},{"PRIVATE_KEY_b":"PRIVATE_COPY"},
                    {"PRIVATE_KEY_a":"y"},{"PRIVATE_KEY_b":"new copy"}))
        r,b=self.report(self.args(),1)
        self.assertEqual(b,self.report(self.args()+["--fail-on","after"],1)[1])
        gate,_=self.report(self.args()+["--fail-on","new-or-changed"],0)
        self.assertEqual("findings",gate["status"])
        self.assertEqual(r["after"],gate["after"])
        self.assertEqual(2,gate["changes"]["unchanged_retained"])
        self.assertEqual(0,gate["gate"]["finding_records"])
        text=self.run_cli(self.args()+["--fail-on","new-or-changed"])
        self.assertEqual((0,b""),(text.returncode,text.stderr))
        self.private(text)
        self.assertIn(b"after findings",text.stdout)
        self.assertIn(b"Gate (new-or-changed): clean",text.stdout)

    def test_changed_mismatch_canonical_printf_signatures_not_copy_equality(self):
        # Explicit and implicit forms compare normalized multiplicities rather
        # than literal order. Changing base or target mismatch label is detected.
        for after_base,after_target,changed in (
            ("%2$d %1$s","%1$d %2$s",0),
            ("%s %d","%1$d %2$s word",0),
            ("%s %d","%1$d %1$d %2$s",1),
            ("%1$s %2$d %2$d","%1$d %2$s",1),
        ):
            for fmt in ("json","android","apple"):
                self.files(({"PRIVATE_KEY_a":"%s %d"},{"PRIVATE_KEY_a":"%d %s"},
                            {"PRIVATE_KEY_a":after_base},{"PRIVATE_KEY_a":after_target}),fmt)
                r,_=self.report(self.args(fmt,"printf")+["--fail-on","new-or-changed"],changed)
                self.assertEqual(changed,r["changes"]["changed_retained_mismatch"])
                self.assertEqual(1-changed,r["changes"]["unchanged_retained"])

    def test_checked_transitions_are_disclosed_not_gated(self):
        before={"PRIVATE_KEY_keep":"x","PRIVATE_KEY_unsupported":"{n}",
                "PRIVATE_KEY_blank":"x","PRIVATE_KEY_removed":"x","PRIVATE_KEY_missing":"x"}
        after=dict(before)
        del after["PRIVATE_KEY_removed"]
        target=dict(after)
        target["PRIVATE_KEY_unsupported"]="{n!s}"
        target["PRIVATE_KEY_blank"]=""
        del target["PRIVATE_KEY_missing"]
        self.files((before,before,after,target))
        r,_=self.report(self.args()+["--fail-on","new-or-changed"],1)
        self.assertEqual({"total":5,"still_checked":1,"now_skipped_unsupported":1,
                          "now_skipped_empty_translation":1,"no_longer_shared":2},r["previously_checked"])
        self.assertEqual(2,r["gate"]["finding_records"])
        target["PRIVATE_KEY_blank"]="x"
        target["PRIVATE_KEY_missing"]="x"
        self.files((before,before,after,target))
        r,_=self.report(self.args()+["--fail-on","new-or-changed"],0)
        self.assertEqual(1,r["previously_checked"]["now_skipped_unsupported"])
        self.assertEqual(1,r["previously_checked"]["no_longer_shared"])
        self.assertEqual(0,r["after"]["finding_records"])

    def test_code_transition_new_even_if_same_key(self):
        self.files(({"PRIVATE_KEY_a":"x"},{},{"PRIVATE_KEY_a":"x"},{"PRIVATE_KEY_a":""}))
        r,_=self.report(self.args()+["--fail-on","new-or-changed"],1)
        self.assertEqual(counts(1,0,0,0),r["changes"]["resolved"])
        self.assertEqual(counts(0,0,1,0),r["changes"]["new"])
        self.assertEqual(counts(0,0,0,0),r["changes"]["retained"])

    def test_none_mode_coverage_and_empty_catalogs(self):
        self.files(({"PRIVATE_KEY_a":"{n}"},{"PRIVATE_KEY_a":"x"},{},{}))
        r,_=self.report(self.args(mode="none"),0)
        self.assertEqual(1,r["before"]["placeholder_coverage"]["not_checked_disabled"])
        self.assertEqual(0,r["previously_checked"]["total"])
        self.assertEqual(0,r["after"]["base_keys"])

    def test_deterministic_input_order_and_no_discovery(self):
        maps=({"PRIVATE_KEY_A":"{a}","PRIVATE_KEY_a":"x","PRIVATE_KEY_c":"x"},
              {"PRIVATE_KEY_A":"x","PRIVATE_KEY_a":""},
              {"PRIVATE_KEY_A":"x","PRIVATE_KEY_a":"x","PRIVATE_KEY_c":"x"},
              {"PRIVATE_KEY_c":"x","PRIVATE_KEY_a":"","PRIVATE_KEY_A":"x"})
        self.files(maps)
        (self.directory / "PRIVATE_COPY_unused").write_bytes(b"invalid")
        r,b=self.report(self.args(),1)
        self.files(maps, reverse=True)
        self.assertEqual((r,b),self.report(self.args(),1))
        self.assertEqual(b,self.report(["--",*self.args()],1)[1])

    def test_actual_four_bounded_role_reads_and_no_discovery(self):
        self.files(({"PRIVATE_KEY_a":"x"},)*4)
        unused=self.directory/"PRIVATE_COPY_unused"
        unused.write_bytes(b"malformed")
        watched={role:str(path) for role,path in zip(ROLES,self.paths)}
        watched["unused"]=str(unused)
        # Count returned streams and bounded reads, not raw CPython 3.9
        # audit multiplicity (Path.open may emit two open events). An open
        # of any watched path outside the real stream wrapper still fails.
        snippet=r"""
import json, os, runpy, sys
from pathlib import Path
arguments=json.loads(sys.argv[1])
watched=json.loads(sys.argv[2])
reverse={path:label for label,path in watched.items()}
root=os.path.dirname(next(iter(watched.values())))
counts={label:{"attempts":0,"streams":0,"reads":[],"closed":0,
               "audited":False,"unwrapped":0} for label in watched}
discovery=[]
active=None
original_open=Path.open
class Observed:
    def __init__(self,stream,label):
        self.stream,self.label=stream,label
    def __enter__(self):
        self.stream.__enter__()
        return self
    def __exit__(self,*args):
        try:
            return self.stream.__exit__(*args)
        finally:
            counts[self.label]["closed"]+=int(self.stream.closed)
    def __getattr__(self,name):
        return getattr(self.stream,name)
    def read(self,*args,**kwargs):
        data=self.stream.read(*args,**kwargs)
        counts[self.label]["reads"].append([list(args),kwargs,len(data)])
        return data
def open_observed(path,*args,**kwargs):
    global active
    label=reverse.get(os.fsdecode(path))
    if label is None:
        return original_open(path,*args,**kwargs)
    counts[label]["attempts"]+=1
    assert active is None
    active=label
    try:
        stream=original_open(path,*args,**kwargs)
    finally:
        active=None
    counts[label]["streams"]+=1
    return Observed(stream,label)
def observe(event,values):
    if event not in ("open","os.listdir","os.scandir"):
        return
    if isinstance(values[0],int) or values[0] is None:
        return
    path=os.fsdecode(values[0])
    if event=="open":
        label=reverse.get(path)
        if label is not None:
            counts[label]["audited"]=True
            if active!=label:
                counts[label]["unwrapped"]+=1
    elif path==root or path.startswith(root+os.sep):
        discovery.append(event)
Path.open=open_observed
sys.addaudithook(observe)
sys.argv=["l10n_doctor"]+arguments
try:
    runpy.run_module("l10n_doctor",run_name="__main__")
except SystemExit:
    print(json.dumps({"counts":counts,"discovery":discovery}),file=sys.stderr)
    raise
"""
        before=self.snapshot()
        idle={"attempts":0,"streams":0,"reads":[],"closed":0,"audited":False,"unwrapped":0}
        for invalid in (False,True):
            args=self.args()+["--output","json"]
            if invalid:
                args+=["--format","json"]
            type(self).calls+=1
            result=subprocess.run([sys.executable,"-B","-c",snippet,json.dumps(args),json.dumps(watched)],
                                  cwd=ROOT,capture_output=True,timeout=30)
            self.assertEqual(2 if invalid else 0,result.returncode,result.stderr)
            if invalid:
                self.assertEqual(b"",result.stdout)
            else:
                self.assertEqual("clean",json.loads(result.stdout)["status"])
            actual=json.loads(result.stderr.splitlines()[-1])
            expected={label:idle if invalid or label=="unused" else
                      {"attempts":1,"streams":1,"reads":[[[4*1024*1024+1],{},Path(path).stat().st_size]],
                       "closed":1,"audited":True,"unwrapped":0} for label,path in watched.items()}
            self.assertEqual({"counts":expected,"discovery":[]},actual)
        self.assertEqual(before,self.snapshot())

    def test_late_and_early_invalid_files_fixed_role_only(self):
        for fmt in ("json","android","apple"):
            for index in range(4):
                with self.subTest(fmt=fmt,role=ROLES[index]):
                    self.files(({},)*4,fmt)
                    self.paths[index].write_bytes(b"PRIVATE_COPY")
                    before=self.snapshot()
                    self.reject(self.args(fmt),ROLES[index].encode())
                    self.assertEqual(before,self.snapshot())
        self.files(({},)*4)
        self.paths[-1].unlink()
        self.reject(self.args(),b"after-target catalog")
        self.paths[-1].mkdir()
        self.reject(self.args(),b"after-target catalog")
        self.paths[-1].rmdir()
        if hasattr(os, "mkfifo"):
            os.mkfifo(self.paths[-1])
            try:
                self.reject(self.args(),b"regular file")
            finally:
                self.paths[-1].unlink()

    def test_exact_file_bound_and_duplicate_invalid(self):
        self.files(({},)*4)
        raw=b"{}"+b" "*(4*1024*1024-2)
        self.paths[-1].write_bytes(raw)
        self.report(self.args(),0)
        self.paths[-1].write_bytes(raw+b" ")
        self.reject(self.args(),b"4 MiB")
        self.paths[-1].write_bytes(b'{"PRIVATE_KEY_x":"a","PRIVATE_KEY_x":"b"}')
        self.reject(self.args(),b"duplicate")

    def test_malformed_arguments_safe_and_never_read(self):
        args=self.args()
        for extra in (
            ["--format","json"],["--before-base","PRIVATE_ARGUMENT"],["--after-target",""],
            ["--placeholders","named"],["--fail-on","after","--fail-on","after"],
            ["--output","json","--output","text"],["--fail-on","PRIVATE_ARGUMENT"],
            ["--output","html"],["--details"],["--unknown","PRIVATE_ARGUMENT"],["--bef","PRIVATE_ARGUMENT"],
        ):
            # Files are deliberately absent: argument validation must happen
            # before the first access, so no catalog diagnostic should win.
            result=self.reject(args+extra,b"compare-release")
            self.assertNotIn(b"catalog:",result.stderr)
        self.reject(["compare-release"],b"compare-release")
        for arg in ("--unknown","-Q"):
            result=self.reject([arg,*args],privacy=False)
            self.private(result)
        self.private(self.reject(["--unknown","--",*args],privacy=False))
        result=self.run_cli(["--","compare-release","--help"])
        self.assertEqual((0,b""),(result.returncode,result.stderr))
        self.assertIn(b"--fail-on",result.stdout)

    def test_closed_output_failure(self):
        self.files(({},)*4)
        read,write=os.pipe()
        os.close(read)
        try:
            result=subprocess.run([sys.executable,"-B","-m","l10n_doctor",*self.args()],
                                  cwd=ROOT,stdout=write,stderr=subprocess.PIPE,timeout=30)
        finally:
            os.close(write)
        self.assertEqual(2,result.returncode,result.stderr)
        self.assertIn(b"unable to write report",result.stderr)
        self.assertNotIn(b"PRIVATE",result.stderr)


if __name__ == "__main__":
    unittest.main()
