"""Real offline release HTML parity, privacy, gate semantics, and delivery."""

import json
import os
from html.parser import HTMLParser
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
ROLES = ("before-base", "before-target", "after-base", "after-target")


class CountHTML(HTMLParser):
    """Inspect actual output without trusting the renderer or browser JS."""

    def __init__(self, payload):
        super().__init__(convert_charrefs=True)
        self.metrics = {}
        self.states = {}
        self.tags = []
        self.attrs = []
        self.ids = []
        self.links = []
        self.aria_refs = []
        self.capture = None
        self.feed(payload.decode("utf-8"))
        self.close()

    def handle_starttag(self, tag, pairs):
        attrs = dict(pairs)
        self.tags.append(tag)
        self.attrs.extend(pairs)
        if "id" in attrs:
            self.ids.append(attrs["id"])
        if tag == "a":
            self.links.append(attrs.get("href"))
        if "aria-labelledby" in attrs:
            self.aria_refs.append(attrs["aria-labelledby"])
        if "data-metric" in attrs:
            assert self.capture is None
            assert tag in ("dd", "td")
            self.capture = (tag, attrs["data-metric"], [])
        if "data-state" in attrs:
            assert attrs["data-state"] not in self.states
            self.states[attrs["data-state"]] = attrs["data-status"]

    def handle_data(self, data):
        if self.capture is not None:
            self.capture[2].append(data)

    def handle_endtag(self, tag):
        if self.capture is not None and tag == self.capture[0]:
            _, name, parts = self.capture
            assert name not in self.metrics
            self.metrics[name] = "".join(parts)
            self.capture = None


def scalars(report, prefix=""):
    result = {}
    for key, value in report.items():
        if key == "status":
            continue
        name = prefix + key
        if isinstance(value, dict):
            result.update(scalars(value, name+"."))
        else:
            result[name] = str(value)
    return result


class ReleaseHTMLContract(unittest.TestCase):
    calls = 0

    @classmethod
    def tearDownClass(cls):
        print(f"L10n release HTML contract: {cls.calls} actual CLI subprocesses.")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="l10n-release-html-private-")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.paths = [self.base/("PRIVATE_PATH_" + role) for role in ROLES]
        self.unused = self.base/"PRIVATE_PATH_not_selected"
        self.unused.write_bytes(b"PRIVATE_COPY invalid")

    def write(self, maps, fmt):
        for p, catalog in zip(self.paths, maps):
            items = list(catalog.items())
            if fmt == "json":
                raw = json.dumps(catalog, ensure_ascii=False)
            elif fmt == "android":
                raw = "<resources>" + "".join(
                    f'<string name="{key}">{escape(value)}</string>' for key, value in items
                ) + "</resources>"
            else:
                raw = "\n".join(json.dumps(k, ensure_ascii=False) + " = " +
                                json.dumps(v, ensure_ascii=False) + ";" for k, v in items)
            p.write_bytes(raw.encode("utf-8"))

    def snapshot(self):
        return {p.name:(p.stat().st_mtime_ns,p.read_bytes()) for p in self.base.iterdir()}

    def args(self, fmt, mode, gate):
        return (["compare-release","--format",fmt] +
                [part for role,p in zip(ROLES,self.paths) for part in ("--"+role,str(p))] +
                ["--placeholders",mode,"--fail-on",gate])

    def run_cli(self, args):
        type(self).calls += 1
        p = subprocess.run([sys.executable,"-B","-m","l10n_doctor",*args],
                           cwd=ROOT,capture_output=True,timeout=30)
        return p.returncode,p.stdout,p.stderr

    def private(self, payload):
        for secret in (b"PRIVATE_PATH",b"PRIVATE_KEY",b"PRIVATE_COPY",b"PRIVATE_SIGNATURE",b"PRIVATE_ARGUMENT",
                       b"Traceback",str(self.base).encode("utf-8")):
            self.assertNotIn(secret,payload)

    def compare(self,args):
        before = self.snapshot()
        expected = self.run_cli(args+["--output","json"])
        actual = self.run_cli(args+["--output","html"])
        self.assertEqual((expected[0],b""),(actual[0],actual[2]),actual[2])
        self.assertIn(expected[0],(0,1))
        self.assertEqual(b"",expected[2])
        self.private(actual[1])
        self.assertTrue(actual[1].startswith(b"<!doctype html>"))
        self.assertLess(len(actual[1]),30000)
        report = json.loads(expected[1])
        html = CountHTML(actual[1])
        values = scalars(report)
        values["after_overview.finding_records"]=str(report["after"]["finding_records"])
        values["gate_overview.finding_records"]=str(report["gate"]["finding_records"])
        self.assertEqual(values,html.metrics)
        self.assertEqual({"after_overview":report["status"],"gate_overview":report["gate"]["status"],
                          "before":report["before"]["status"],"after":report["after"]["status"],
                          "gate":report["gate"]["status"]},html.states)
        self.assertEqual(len(html.ids),len(set(html.ids)))
        self.assertTrue(all(href and href.startswith("#") and href[1:] in html.ids for href in html.links))
        self.assertTrue(all(ref in html.ids for ref in html.aria_refs))
        self.assertEqual(3,html.tags.count("table"))
        self.assertEqual(3,html.tags.count("caption"))
        self.assertEqual(1,html.tags.count("h1"))
        self.assertIn(("scope","row"),html.attrs)
        self.assertIn(("scope","col"),html.attrs)
        for tag in ("script","link","img","iframe","object","embed","form","input","svg","video","audio"):
            self.assertNotIn(tag,html.tags)
        for name,value in html.attrs:
            self.assertFalse(name.startswith("on") or name in ("src","srcset","action","style"))
        self.assertNotIn(b"url(",actual[1])
        self.assertNotIn(b"@import",actual[1])
        self.assertIn(b"default-src 'none'",actual[1])
        self.assertIn(b"Coverage transitions are not extra gate findings",actual[1])
        self.assertIn(b"not a release-readiness certification",actual[1])
        self.assertEqual(before,self.snapshot())
        return report,actual[1]

    def test_exact_json_projection_all_formats_modes_gates(self):
        for fmt in ("json","android","apple"):
            for mode in ("none","named","printf"):
                signature = "{PRIVATE_SIGNATURE_a}" if mode != "printf" else "%1$s"
                wrong = "{PRIVATE_SIGNATURE_b}" if mode != "printf" else "%1$d"
                other = "{PRIVATE_SIGNATURE_c}" if mode != "printf" else "%2$s"
                unsupported = "{n:03}" if mode != "printf" else "%@"
                maps=(
                    {"PRIVATE_KEY_a":signature,"PRIVATE_KEY_b":"x","PRIVATE_KEY_c":"x",
                     "PRIVATE_KEY_d":signature,"PRIVATE_KEY_e":"PRIVATE_COPY"},
                    {"PRIVATE_KEY_a":wrong,"PRIVATE_KEY_c":"x","PRIVATE_KEY_d":signature,
                     "PRIVATE_KEY_e":"","PRIVATE_KEY_old":"x"},
                    {"PRIVATE_KEY_a":signature,"PRIVATE_KEY_b":"x","PRIVATE_KEY_c":"x",
                     "PRIVATE_KEY_d":signature,"PRIVATE_KEY_e":"PRIVATE_COPY"},
                    {"PRIVATE_KEY_a":other,"PRIVATE_KEY_b":"x","PRIVATE_KEY_d":unsupported,
                     "PRIVATE_KEY_e":"x","PRIVATE_KEY_new":"x"},
                )
                self.write(maps,fmt)
                for gate in ("after","new-or-changed"):
                    with self.subTest(fmt=fmt,mode=mode,gate=gate):
                        report,payload=self.compare(self.args(fmt,mode,gate))
                        self.assertEqual(report["status"],"findings")
                        self.assertEqual(report["gate"]["status"],"findings")
                        self.assertEqual(report["before"]["finding_records"]>0,True)
                        if mode!="none":
                            self.assertEqual(1,report["changes"]["changed_retained_mismatch"])
                            self.assertEqual(1,report["previously_checked"]["now_skipped_unsupported"])
                        self.assertIn(b"Changed mismatch signatures do not establish worsening",payload)

    def test_gate_clean_after_findings_and_distinct_status(self):
        maps=({"PRIVATE_KEY_x":"x"},{},{"PRIVATE_KEY_x":"y"},{})
        for fmt in ("json","android","apple"):
            self.write(maps,fmt)
            report,payload=self.compare(self.args(fmt,"none","new-or-changed"))
            self.assertEqual("findings",report["status"])
            self.assertEqual("clean",report["gate"]["status"])
            self.assertIn(b"The selected gate has no findings, but after findings remain.",payload)
            report,payload=self.compare(self.args(fmt,"none","after"))
            self.assertEqual("findings",report["gate"]["status"])
            self.assertNotIn(b"The selected gate has no findings, but after findings remain.",payload)

    def test_equal_total_replacement_and_empty_clean(self):
        self.write(({"PRIVATE_KEY_x":"x","PRIVATE_KEY_y":"x"},{"PRIVATE_KEY_x":"x"},
                    {"PRIVATE_KEY_x":"x","PRIVATE_KEY_y":"x"},{"PRIVATE_KEY_y":"x"}),"json")
        report,p=self.compare(self.args("json","named","new-or-changed"))
        self.assertEqual(1,report["changes"]["new"]["finding_records"])
        self.assertEqual(1,report["changes"]["resolved"]["finding_records"])
        self.assertIn(b"Equal totals, different finding identities",p)
        self.write(({},)*4,"json")
        report,p=self.compare(self.args("json","none","after"))
        self.assertEqual("clean",report["status"])
        self.assertNotIn(b"Equal totals, different finding identities",p)
        self.assertNotIn(b"after findings remain",p)

    def test_deterministic_html_and_equivalent_output_spelling(self):
        maps=({"PRIVATE_KEY_a":"{n}","PRIVATE_KEY_b":"x"},{"PRIVATE_KEY_a":"x"},
              {"PRIVATE_KEY_a":"{n}","PRIVATE_KEY_b":"x"},{"PRIVATE_KEY_a":"{n}","PRIVATE_KEY_b":"x"})
        self.write(maps,"json")
        args=self.args("json","named","after")
        _,payload=self.compare(args)
        self.write(tuple(dict(reversed(list(m.items()))) for m in maps),"json")
        self.assertEqual((0,payload,b""),self.run_cli(args+["--output=html"]))
        self.assertEqual((0,payload,b""),self.run_cli(["--",*args,"--output","html"]))

    def test_all_invalid_roles_atomic_and_malformed_arguments(self):
        for fmt in ("json","android","apple"):
            for idx in range(4):
                self.write(({},)*4,fmt)
                self.paths[idx].write_bytes(b"PRIVATE_COPY invalid")
                before=self.snapshot()
                args=self.args(fmt,"none","after")
                expected=self.run_cli(args+["--output","json"])
                actual=self.run_cli(args+["--output","html"])
                self.assertEqual(expected,actual)
                self.assertEqual((2,b""),actual[:2])
                self.assertIn(ROLES[idx].encode(),actual[2])
                self.private(actual[2])
                self.assertEqual(before,self.snapshot())
        args=self.args("json","none","after")
        for extra in (["--output","html","--output","json"],["--format","json","--output","html"],
                      ["--after-target","","--output=html"],["--output","html","--unknown","PRIVATE_ARGUMENT"],
                      ["--output","html","--details"],["--output","PRIVATE_ARGUMENT"]):
            r=self.run_cli(args+extra)
            self.assertEqual((2,b""),r[:2])
            self.private(r[2])
        r=self.run_cli(["--unknown",*args,"--output","html"])
        self.assertEqual((2,b""),r[:2])
        self.private(r[2])

    def test_large_counts_constant_structure_and_no_private_values(self):
        m={f"PRIVATE_KEY_{i}":"PRIVATE_COPY" for i in range(20000)}
        maps=(m,{k:v for i,(k,v) in enumerate(m.items()) if i<10000},
                m,{k:v for i,(k,v) in enumerate(m.items()) if i>=10000})
        self.write(maps,"json")
        report,payload=self.compare(self.args("json","named","new-or-changed"))
        self.assertEqual(10000,report["changes"]["new"]["finding_records"])
        self.assertEqual(10000,report["changes"]["resolved"]["finding_records"])
        self.assertLess(len(payload),20000)

    def test_closed_output_error_and_help(self):
        self.write(({},)*4,"json")
        args=self.args("json","none","after")+["--output","html"]
        read,write=os.pipe()
        os.close(read)
        try:
            type(self).calls+=1
            p=subprocess.run([sys.executable,"-B","-m","l10n_doctor",*args],
                             cwd=ROOT,stdout=write,stderr=subprocess.PIPE,timeout=30)
        finally:
            os.close(write)
        self.assertEqual(2,p.returncode,p.stderr)
        self.assertIn(b"unable to write report",p.stderr)
        self.private(p.stderr)
        r=self.run_cli(["compare-release","--help"])
        self.assertEqual((0,b""),(r[0],r[2]))
        self.assertIn(b"{text,json,html}",r[1])


if __name__ == "__main__":
    unittest.main()
