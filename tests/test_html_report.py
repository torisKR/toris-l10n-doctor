"""Actual compact HTML entrypoints, semantics, privacy and summary parity."""

import json
import os
from html.parser import HTMLParser
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SECRETS = (b"PRIVATE_PATH", b"PRIVATE_KEY", b"PRIVATE_COPY", b"PRIVATE_PLACEHOLDER")


class ReportHTML(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.regions = [None]
        self.metrics = {}
        self.status = {}
        self.labels = {}
        self.ids = []
        self.links = []
        self.tags = []
        self.attributes = []
        self.details_open = []
        self.capture = None
        self.feed(text)
        self.close()

    def handle_starttag(self, tag, pairs):
        a = dict(pairs)
        self.tags.append(tag)
        self.attributes.extend(pairs)
        if "id" in a:
            self.ids.append(a["id"])
        if tag in ("header", "section", "article"):
            self.regions.append(a.get("id", self.regions[-1]))
        region = self.regions[-1]
        if "data-metric" in a:
            assert self.capture is None
            self.capture = (region, a["data-metric"], [])
        elif "data-target-label" in a:
            assert self.capture is None
            self.capture = (region, "label", [])
        elif "data-status" in a:
            self.status[region] = a["data-status"]
        if tag == "a":
            self.links.append(a.get("href"))
        if tag == "details":
            self.details_open.append("open" in a)

    def handle_data(self, data):
        if self.capture is not None:
            self.capture[2].append(data)

    def handle_endtag(self, tag):
        if self.capture is not None and tag in ("dd", "h3"):
            region, key, chunks = self.capture
            value = "".join(chunks)
            if key == "label":
                self.labels[region] = value
            else:
                target = self.metrics.setdefault(region, {})
                assert key not in target
                target[key] = value
            self.capture = None
        if tag in ("header", "section", "article"):
            self.regions.pop()


class HTMLContract(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="l10n-html-contract-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.base = self.root / "PRIVATE_PATH base.json"
        self.a = self.root / "PRIVATE_PATH alpha.json"
        self.b = self.root / "PRIVATE_PATH beta.json"
        self.manifest = self.root / "PRIVATE_PATH settings.json"
        self.unused = self.root / "PRIVATE_PATH unused.json"
        self.unused.write_bytes(b"PRIVATE_COPY invalid")
        self.targets = [("ko-before", self.a), ("ja-after", self.b)]

    def write(self, p, data, fmt):
        if fmt == "json":
            raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        elif fmt == "apple":
            def quote(s):
                return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace(
                    "\n", "\\n").replace("\r", "\\r").replace("\t", "\\t") + '"'
            raw = ("/* synthetic Apple source */\n" + "".join(
                quote(k) + " = " + quote(v) + ";\n" for k,v in data.items()
            )).encode("utf-8")
        else:
            def esc(s):
                return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            raw = ("<resources>" + "".join(f'<string name="{k}">{esc(v)}</string>'
                                          for k,v in data.items()) + "</resources>").encode("utf-8")
        p.write_bytes(raw)

    def fixture(self, fmt, empty=False):
        if empty:
            base, a, b = {}, {}, {}
        else:
            base = {"PRIVATE_KEY_one": "PRIVATE_COPY {PRIVATE_PLACEHOLDER}",
                    "PRIVATE_KEY_blank": "PRIVATE_COPY %1$s", "PRIVATE_KEY_missing": "one",
                    "PRIVATE_KEY_skip": "{n:02} %s %1$d", "PRIVATE_KEY_shared": "한글 & 世界"}
            a = {"PRIVATE_KEY_one": "PRIVATE_COPY {another}", "PRIVATE_KEY_blank": " ",
                 "PRIVATE_KEY_skip": "{n:02} %1$s %d", "PRIVATE_KEY_shared": "다시 & 世界",
                 "PRIVATE_KEY_extra": "extra"}
            if fmt == "apple":
                base["PRIVATE_KEY_object"] = "PRIVATE_COPY %@"
                a["PRIVATE_KEY_object"] = "다시 %1$@"
            b = dict(base)
        for p, data in ((self.base,base), (self.a,a), (self.b,b)):
            self.write(p, data, fmt)

    def args(self, fmt, mode, output, targets=None):
        args = ["check-many", "--format", fmt, "--base", self.base, "--placeholders", mode]
        for label,path in self.targets if targets is None else targets:
            args += ["--target", label, path]
        if output:
            args += ["--output", output]
        return args

    def manifest_args(self, fmt, mode, output, targets=None):
        selected = self.targets if targets is None else targets
        raw = {"schema_version":1,"format":fmt,"base":self.base.name,
               "placeholders":mode,"targets":[{"label":label,"path":path.name}
                       for label,path in selected]}
        # Portable manifest paths cannot contain spaces at the end, but
        # internal spaces here are valid on all supported OSes.
        self.manifest.write_bytes(json.dumps(raw).encode("utf-8"))
        return ["check-manifest", self.manifest, "--output", output]

    def run_raw(self, args, stdout=subprocess.PIPE):
        return subprocess.run([sys.executable,"-B","-m","l10n_doctor",*map(str,args)],
                              cwd=ROOT,stdout=stdout,stderr=subprocess.PIPE,timeout=45)

    def snapshot(self):
        return {p.name:(p.read_bytes(),p.stat().st_mtime_ns,p.stat().st_mode)
                for p in self.root.iterdir()}

    def result(self,r):
        return r.returncode,r.stdout,r.stderr

    def validate(self, html, json_report):
        self.assertTrue(html.startswith(b"<!doctype html>"))
        self.assertTrue(html.rstrip().endswith(b"</html>"))
        for token in SECRETS:
            self.assertNotIn(token,html)
        text=html.decode("utf-8")
        self.assertIn("Checked is not a correctness verdict",text)
        self.assertIn("not runtime localization validation",text)
        self.assertIn("not unique resource keys",text)
        model=ReportHTML(text)
        self.assertEqual(len(model.ids),len(set(model.ids)))
        self.assertTrue(all(link and link.startswith("#") and link[1:] in model.ids for link in model.links))
        self.assertFalse(set(model.tags)&{"script","img","iframe","object","embed","form","input","link","video","audio"})
        self.assertFalse(any(k.startswith("on") or k in ("src","srcset") for k,v in model.attributes))
        self.assertNotIn("url(",text.lower())
        self.assertNotIn("@import",text.lower())
        self.assertIn(("lang","en"),model.attributes)
        self.assertIn(("name","viewport"),model.attributes)
        summary=json_report["summary"]
        expected={"summary":{k:str(json_report[k]) for k in ("format","placeholder_mode","base_keys","target_count")},
                  "totals":{k:str(summary[k]) for k in ("clean_targets","finding_targets","target_keys","finding_records")},
                  "findings":{k:str(v) for k,v in summary["finding_counts"].items()},
                  "coverage":{k:str(v) for k,v in summary["placeholder_coverage"].items()}}
        labels,status={}, {"summary":json_report["status"]}
        for i,row in enumerate(json_report["targets"],1):
            target=f"target-{i}"
            expected[target]={"target_keys":str(row["target_keys"]),"finding_records":str(row["finding_records"]),
                              **{k:str(v) for k,v in row["finding_counts"].items()},
                              **{k:str(v) for k,v in row["placeholder_coverage"].items()}}
            labels[target]=row["label"]
            status[target]=row["status"]
            self.assertIn("#"+target,model.links)
            self.assertIn(("aria-labelledby",target+"-heading"),model.attributes)
        self.assertEqual(model.metrics,expected)
        self.assertEqual(model.labels,labels)
        self.assertEqual(model.status,status)
        self.assertEqual(model.details_open,[len(labels)<=8])
        return model

    def test_direct_and_manifest_html_parity_for_every_format_and_policy(self):
        for fmt in ("json","android","apple"):
            self.fixture(fmt)
            for mode in ("none","named","printf"):
                with self.subTest(fmt=fmt,mode=mode):
                    manifest=self.manifest_args(fmt,mode,"html")
                    before=self.snapshot()
                    json_result=self.run_raw(self.args(fmt,mode,"json"))
                    actual=self.run_raw(self.args(fmt,mode,"html"))
                    other=self.run_raw(manifest)
                    self.assertEqual(json_result.returncode,1,json_result.stderr)
                    self.assertEqual((1,b""),(actual.returncode,actual.stderr))
                    self.assertEqual(self.result(actual),self.result(other))
                    self.validate(actual.stdout,json.loads(json_result.stdout))
                    reordered=self.run_raw(self.args(fmt,mode,"html",self.targets[::-1]))
                    self.assertEqual(self.result(actual),self.result(reordered))
                    self.assertEqual(self.snapshot(),before)

    def test_clean_empty_counts_and_default_text_unchanged(self):
        for fmt in ("json","android","apple"):
            self.fixture(fmt,empty=True)
            text=self.run_raw(self.args(fmt,"none",None))
            explicit=self.run_raw(self.args(fmt,"none","text"))
            self.assertEqual(self.result(text),self.result(explicit))
            prior=self.run_raw(self.args(fmt,"none","json"))
            actual=self.run_raw(self.args(fmt,"none","html"))
            self.assertEqual(0,actual.returncode,actual.stderr)
            self.validate(actual.stdout,json.loads(prior.stdout))
            self.assertIn(b"No local findings",actual.stdout)

    def test_max_target_count_and_long_labels(self):
        for fmt in ("json","apple"):
            self.fixture(fmt,empty=True)
            targets=[(f"L{i:02d}-"+"x"*60,self.a) for i in range(64)]
            actual=self.run_raw(self.args(fmt,"named","html",targets))
            report=self.run_raw(self.args(fmt,"named","json",targets))
            self.assertEqual((0,b""),(actual.returncode,actual.stderr))
            model=self.validate(actual.stdout,json.loads(report.stdout))
            self.assertEqual(64,len(model.labels))
            self.assertEqual([False],model.details_open)
            self.assertEqual(64,len([href for href in model.links if href.startswith("#target-")]))
            manifest=self.run_raw(self.manifest_args(fmt,"named","html",targets[::-1]))
            self.assertEqual(self.result(actual),self.result(manifest))

    def assert_refused(self, result):
        self.assertEqual(2,result.returncode,result.stderr)
        self.assertEqual(b"",result.stdout)
        self.assertTrue(result.stderr)
        for token in SECRETS:
            self.assertNotIn(token,result.stderr)
        self.assertNotIn(b"Traceback",result.stderr)

    def test_html_invalid_late_input_and_args_atomic(self):
        self.fixture("json")
        self.b.write_bytes(b"PRIVATE_COPY invalid")
        manifest=self.manifest_args("json","named","html")
        before=self.snapshot()
        for cli in (self.args("json","named","html"),manifest,
                    self.args("json","named","html")+["--unknown","PRIVATE_COPY"],
                    self.args("json","named","html",[("PRIVATE_KEY!",self.a)]),
                    self.args("json","named","html",[("ko",self.a),("KO",self.b)]),
                    manifest+["--output","json"],manifest+["--unknown"]):
            self.assert_refused(self.run_raw(cli))
        self.assertEqual(self.snapshot(),before)
        json_bad=self.run_raw(self.args("json","named","json"))
        html_bad=self.run_raw(self.args("json","named","html"))
        self.assertEqual(self.result(json_bad),self.result(html_bad))
        self.b.unlink()
        self.assert_refused(self.run_raw(manifest))

    def test_apple_decoding_coverage_and_late_invalid_atomic(self):
        self.targets = [("a-good", self.a), ("z-bad", self.b)]
        self.base.write_bytes(
            b'"PRIVATE_KEY\\U005Fscore" = "Score %d";'
            b'"PRIVATE_KEY_object" = "PRIVATE_COPY %@";'
            b'"PRIVATE_KEY_rocket" = "\\UD83D\\UDE80";'
        )
        self.a.write_bytes(
            b'"PRIVATE_KEY_score" = "Score %s";'
            b'"PRIVATE_KEY_object" = "PRIVATE_COPY %1$@";'
            b'"PRIVATE_KEY_rocket" = "\\UD83D\\UDE80";'
        )
        self.b.write_bytes(self.base.read_bytes())
        args = self.manifest_args("apple","printf","html")
        before = self.snapshot()
        json_result = self.run_raw(self.args("apple","printf","json"))
        html_result = self.run_raw(self.args("apple","printf","html"))
        self.assertEqual((1,b""),(html_result.returncode,html_result.stderr))
        self.assertEqual(self.result(html_result),self.result(self.run_raw(args)))
        report = json.loads(json_result.stdout)
        self.assertEqual(report["format"],"apple")
        self.assertEqual(report["summary"]["finding_counts"]["placeholder_mismatch"],1)
        self.assertEqual(report["summary"]["placeholder_coverage"]["skipped_unsupported"],2)
        self.validate(html_result.stdout,report)
        self.assertEqual(self.snapshot(),before)

        for bad in (
            b'"PRIVATE_KEY" = "PRIVATE_COPY"; "\\U0050RIVATE_KEY" = "duplicate";',
            b'"PRIVATE_KEY" = "\\q";',
            bytes([0xff]),
        ):
            with self.subTest(bad=bad):
                self.b.write_bytes(bad)
                before = self.snapshot()
                for output in ("html","json","text"):
                    direct = self.run_raw(self.args("apple","printf",output))
                    manifest = self.run_raw(["check-manifest",self.manifest,"--output",output])
                    self.assert_refused(direct)
                    self.assertEqual(self.result(direct),self.result(manifest))
                    self.assertIn(b"target z-bad catalog:",direct.stderr)
                self.assertEqual(self.snapshot(),before)

    def test_apple_and_html_usage_selection_keeps_old_diagnostics(self):
        self.fixture("apple")
        valid = self.args("apple","printf","json")
        for output in ("bad","html"):
            result = self.run_raw(valid[:-2]+["--output",output,"--unknown","PRIVATE_PATH"])
            self.assert_refused(result)
            self.assertIn(b"{json,android,apple}",result.stderr)
            self.assertIn(b"{text,json}",result.stderr)
            self.assertNotIn(b"{text,json,html}",result.stderr)
        for command in ("check-many","check-manifest"):
            standalone = self.run_raw([command,"--help"])
            self.assertEqual(0,standalone.returncode)
            self.assertIn(b"apple",standalone.stdout)
            self.assertIn(b"{text,json,html}",standalone.stdout)
            combined = self.run_raw([command,"--help","--output","json"])
            self.assertEqual(0,combined.returncode)
            self.assertNotIn(b"{text,json,html}",combined.stdout)
        pair = self.run_raw(["check","--help"])
        self.assertIn(b"apple",pair.stdout)
        self.assertNotIn(b"{text,json,html}",pair.stdout)

    def test_old_parser_errors_and_new_help(self):
        self.fixture("json")
        for command in ("check-many","check-manifest"):
            help_result=self.run_raw([command,"--help"])
            self.assertEqual(0,help_result.returncode)
            self.assertIn(b"{text,json,html}",help_result.stdout)
            for args in ([command],[command,"--unknown"],[command,"--output","bad"]):
                bad=self.run_raw(args)
                self.assert_refused(bad)
                self.assertIn(b"{text,json}",bad.stderr)
                self.assertNotIn(b"{text,json,html}",bad.stderr)
        # The detailed single-pair command does not gain HTML output.
        self.assertEqual(2,self.run_raw(["check","--format","json","--base",self.base,"--target",self.a,"--output","html"]).returncode)
        self.assertNotIn(b"{text,json,html}",self.run_raw(["check","--help"]).stdout)

    def test_html_closed_output_retains_error_exit(self):
        self.fixture("json",empty=True)
        read_fd,write_fd=os.pipe()
        os.close(read_fd)
        with os.fdopen(write_fd,"wb",buffering=0) as target:
            actual=self.run_raw(self.args("json","none","html"),stdout=target)
        self.assertEqual(2,actual.returncode,actual.stderr)
        self.assertIn(b"error: unable to write report",actual.stderr)
        self.assertNotIn(b"Traceback",actual.stderr)

    def test_renderer_escapes_even_non_cli_label(self):
        from l10n_doctor.html_report import render_html
        self.fixture("json",empty=True)
        report=json.loads(self.run_raw(self.args("json","none","json")).stdout)
        label='<&"\'>'
        report["targets"][0]["label"]=label
        html=render_html(report)
        self.assertNotIn(label,html)
        self.assertIn('&lt;&amp;&quot;&#x27;&gt;',html)
        self.assertEqual(ReportHTML(html).labels["target-1"],label)

    def test_documented_html_examples(self):
        for p in ("examples/check-manifest.json","examples/android/check-manifest.json",
                  "examples/apple/check-manifest.json"):
            with self.subTest(path=p):
                report=self.run_raw(["check-manifest",p,"--output","json"])
                actual=self.run_raw(["check-manifest",p,"--output","html"])
                self.assertEqual((1,b""),(actual.returncode,actual.stderr))
                self.validate(actual.stdout,json.loads(report.stdout))


if __name__ == "__main__":
    unittest.main()
