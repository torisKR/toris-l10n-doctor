"""Explicit plural group reader, local policy, actual CLI and privacy contracts."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from xml.sax.saxutils import escape

from l10n_doctor.android_plurals import MAX_GROUPS, QUANTITIES, load_plural_catalog
from l10n_doctor.parser import CatalogError, MAX_INPUT_BYTES


REPO = Path(__file__).resolve().parents[1]
PRIVATE = (b"PRIVATE_PATH", b"PRIVATE_KEY", b"PRIVATE_COPY", b"PRIVATE_ARGUMENT")


def xml_catalog(mapping):
    return ("<?xml version='1.0' encoding='UTF-8'?>\n<resources>\n" + "".join(
        f'<plurals name="{key}">' + "".join(
            f'<item quantity="{quantity}">{escape(value)}</item>'
            for quantity, value in items.items()
        ) + "</plurals>\n"
        for key, items in mapping.items()
    ) + "</resources>").encode("utf-8")


class PluralReaderTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "PRIVATE_PATH.plurals.xml"

    def parse(self, data):
        self.path.write_bytes(data.encode("utf-8") if isinstance(data, str) else data)
        before = self.path.read_bytes(), self.path.stat().st_mtime_ns
        try:
            return load_plural_catalog(self.path)
        finally:
            self.assertEqual((self.path.read_bytes(), self.path.stat().st_mtime_ns), before)

    def test_exact_xml_decoding_categories_comments_and_case(self):
        data = (
            '<?xml version="1.0" encoding="UTF-8"?>\r\n<!-- before -->'
            '<resources><!-- groups --><plurals name="Entries_1"><!-- items -->'
            '<item quantity="zero">0</item><item quantity="one">A &amp; B</item>'
            '<item quantity="two">두 개</item><item quantity="few">&#xAC00; &#128640;</item>'
            '<item quantity="many">a\r\nb</item><item quantity="other"/></plurals>'
            '<plurals name="entries_1"><item quantity="other"> </item></plurals></resources>'
        )
        self.assertEqual(self.parse(data), {
            "Entries_1": {"zero": "0", "one": "A & B", "two": "두 개",
                          "few": "가 🚀", "many": "a\nb", "other": ""},
            "entries_1": {"other": " "},
        })
        self.assertEqual(self.parse("<resources/>"), {})
        self.assertEqual(self.parse("<resources><!-- empty --></resources>"), {})

    def test_invalid_structure_duplicate_name_or_category_and_identifier(self):
        valid = '<plurals name="n"><item quantity="other">x</item></plurals>'
        cases = (
            "", "<root/>", "<resources a='b'/>", "<resources>outside</resources>",
            "<resources/>" + "<resources/>", "<resources><string name='x'>x</string></resources>",
            "<resources><string-array name='x'><item>y</item></string-array></resources>",
            "<resources><plurals/></resources>", "<resources><plurals name='x'/></resources>",
            "<resources><plurals name='x' formatted='false'><item quantity='other'>x</item></plurals></resources>",
            "<resources><plurals name='x'>outside<item quantity='other'>x</item></plurals></resources>",
            "<resources><plurals name='x'><item>text</item></plurals></resources>",
            "<resources><plurals name='x'><item quantity='many' text='x'>x</item></plurals></resources>",
            "<resources><plurals name='x'><item quantity='OTHER'>x</item></plurals></resources>",
            "<resources><plurals name='x'><item quantity='several'>x</item></plurals></resources>",
            "<resources><plurals name='x'><item quantity='other'><b>x</b></item></plurals></resources>",
            "<resources><plurals name='x'><item quantity='other'>x<!-- inside -->y</item></plurals></resources>",
            "<resources><plurals name='x'><item quantity='other'>x</item><item quantity='oth&#101;r'>y</item></plurals></resources>",
            "<resources>" + valid + valid + "</resources>",
            "<resources>" + valid + "<plurals name='&#110;'><item quantity='other'>x</item></plurals></resources>",
            "<resources><plurals name=''><item quantity='other'>x</item></plurals></resources>",
            "<resources><plurals name='한글'><item quantity='other'>x</item></plurals></resources>",
            "<resources><plurals name='a.b'><item quantity='other'>x</item></plurals></resources>",
            "<resources><plurals name='1x'><item quantity='other'>x</item></plurals></resources>",
            "<resources><plurals name='" + "a"*257 + "'><item quantity='other'>x</item></plurals></resources>",
        )
        for text in cases:
            with self.subTest(text=text[:75]), self.assertRaises(CatalogError):
                self.parse(text)
        longest = "N" + "x"*255
        self.assertEqual(self.parse(xml_catalog({longest:{"other":"x"}})), {longest:{"other":"x"}})

    def test_refuse_declarations_encoding_markup_references_and_android_escapes(self):
        def group(value):
            return "<resources><plurals name='PRIVATE_KEY'><item quantity='other'>" + value + "</item></plurals></resources>"
        controls = (
            "<?xml version='1.1'?><resources/>",
            "<?xml version='1.0' encoding='UTF-16'?><resources/>",
            "<!DOCTYPE resources SYSTEM 'file:///PRIVATE_PATH'><resources/>",
            "<!DOCTYPE resources [<!ENTITY secret 'PRIVATE_COPY'>]>" + group("&secret;"),
            "<!DOCTYPE resources [<!ENTITY % secret SYSTEM 'file:///PRIVATE_PATH'> %secret;]><resources/>",
            "<resources xmlns='urn:private'/>", "<resources xmlns:x='urn:private'/>",
            "<resources><?private x?></resources>", group("<![CDATA[PRIVATE_COPY]]>"),
            group("&unknown;"), group("&#0;"), group("&#xD800;"),
            group("&#x5c;n"), group("&quot;PRIVATE_COPY&quot;"), group("&apos;"),
            group(" @string/private"), group("&#64;string/private"), group("&#63;attr/private"),
            group("PRIVATE_COPY\\n"), group("raw quote \""),
        )
        for raw in controls:
            with self.subTest(raw=raw[:80]), self.assertRaises(CatalogError) as caught:
                self.parse(raw)
            for token in ("PRIVATE_PATH","PRIVATE_KEY","PRIVATE_COPY"):
                self.assertNotIn(token, str(caught.exception))
        for raw in (b"\xef\xbb\xbf<resources/>", b"<resources>\xff</resources>",
                    b"<resources>\xed\xa0\x80</resources>", "<resources/>".encode("utf-16"),
                    "<resources/>".encode("utf-16-le"), "<resources/>".encode("utf-32-be")):
            with self.subTest(raw=raw[:35]), self.assertRaises(CatalogError):
                self.parse(raw)

    def test_exact_bound_and_bounded_read_even_on_small_stat_observations(self):
        fixed = b"<resources><plurals name='n'><item quantity='other'>x</item></plurals></resources>"
        raw = fixed + b" " * (MAX_INPUT_BYTES - len(fixed))
        self.assertEqual(self.parse(raw), {"n":{"other":"x"}})
        with self.assertRaisesRegex(CatalogError,"4 MiB"):
            self.parse(raw+b" ")
        small = self.path.with_name("small")
        small.write_bytes(b"")
        info = small.stat()
        with patch.object(Path,"stat",return_value=info), \
             patch("l10n_doctor.parser.os.fstat", return_value=info):
            with self.assertRaisesRegex(CatalogError,"4 MiB"):
                load_plural_catalog(self.path)

    def test_group_limit_exact_and_plus_one(self):
        def raw(n):
            return ("<resources>" + "".join(
                f'<plurals name="g{i}"><item quantity="other">x</item></plurals>'
                for i in range(n)
            ) + "</resources>").encode("ascii")
        self.assertEqual(len(self.parse(raw(MAX_GROUPS))), MAX_GROUPS)
        with self.assertRaisesRegex(CatalogError,"20000 group limit"):
            self.parse(raw(MAX_GROUPS+1))

    def test_missing_directory_and_explicit_regular_symlink(self):
        with self.assertRaisesRegex(CatalogError,"cannot access"):
            load_plural_catalog(self.path)
        with self.assertRaisesRegex(CatalogError,"regular file"):
            load_plural_catalog(self.path.parent)
        self.path.write_bytes(xml_catalog({"x":{"other":"x"}}))
        link=self.path.with_name("link")
        try:
            link.symlink_to(self.path)
        except (OSError,NotImplementedError):
            self.skipTest("symlink unavailable")
        self.assertEqual(load_plural_catalog(link),{"x":{"other":"x"}})


class PluralCLIContract(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="l10n plurals ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.base = self.root/"PRIVATE_PATH base.xml"
        self.target = self.root/"PRIVATE_PATH target.xml"
        self.unused = self.root/"PRIVATE_PATH ignored.xml"
        self.unused.write_bytes(b"PRIVATE_COPY invalid")
        self.write({}, {})

    def write(self, base, target):
        self.base.write_bytes(xml_catalog(base))
        self.target.write_bytes(xml_catalog(target))

    def snapshot(self):
        return {p.name:(p.read_bytes(),p.stat().st_mtime_ns,p.stat().st_mode)
                for p in self.root.iterdir() if p.is_file() and not p.is_symlink()}

    def run_raw(self, args, stdout=subprocess.PIPE):
        before=self.snapshot()
        p=subprocess.run([sys.executable,"-B","-m","l10n_doctor",*map(str,args)],
                         cwd=REPO,stdout=stdout,stderr=subprocess.PIPE,timeout=30)
        self.assertEqual(self.snapshot(),before)
        return p

    def args(self, *extra, base=None, target=None):
        return ["check-plurals","--base",base if base is not None else self.base,
                "--target",target if target is not None else self.target,*extra]

    def json(self,*flags,status=0):
        p=self.run_raw(self.args("--output","json",*flags))
        self.assertEqual(p.returncode,status,p.stderr)
        self.assertEqual(p.stderr,b"")
        report=json.loads(p.stdout)
        self.assertEqual(report["plural_schema_version"],1)
        self.assertEqual(report["status"],"clean" if status==0 else "findings")
        self.assertEqual(report["finding_records"],sum(report["finding_counts"].values()))
        self.assertEqual(report["base_items"],sum(report["quantity_counts"]["base"].values()))
        self.assertEqual(report["target_items"],sum(report["quantity_counts"]["target"].values()))
        c=report["placeholder_coverage"]
        self.assertEqual(c["shared_items"],c["checked"]+c["skipped_blank"]+c["skipped_unsupported"]+c["not_checked_disabled"])
        self.assertEqual(report["base_only_items"],report["base_items"]-c["shared_items"])
        self.assertEqual(report["target_only_items"],report["target_items"]-c["shared_items"])
        for token in (b"PRIVATE_PATH",b"PRIVATE_COPY",b"PRIVATE_ARGUMENT"):
            self.assertNotIn(token,p.stdout)
        if "--details" not in flags:
            self.assertNotIn(b"PRIVATE_KEY",p.stdout)
            self.assertNotIn("findings",report)  # count-only contract
        else:
            self.assertEqual(report["finding_records"],len(report["findings"]))
        return report

    def refused(self,args):
        p=self.run_raw(args)
        self.assertEqual(p.returncode,2,p.stderr+p.stdout)
        self.assertEqual(p.stdout,b"")
        self.assertTrue(p.stderr)
        for token in (*PRIVATE,b"Traceback"):
            self.assertNotIn(token,p.stderr)
        return p

    def test_independent_quantity_sets_without_locale_inference(self):
        self.write({"PRIVATE_KEY":{"one":"%d item","other":"%d items"}},
                   {"PRIVATE_KEY":{"few":"%s articles","many":"%s articles","other":"%d items"}})
        r=self.json("--base-require","one","--target-require","few",
                    "--target-require","many","--placeholders","printf")
        self.assertEqual(r["required_quantities"],{"base":["one","other"],"target":["few","many","other"]})
        self.assertEqual((r["base_only_items"],r["target_only_items"]),(1,2))
        self.assertEqual(r["placeholder_coverage"],{"shared_items":1,"checked":1,
            "skipped_unsupported":0,"skipped_blank":0,"not_checked_disabled":0})
        self.assertEqual(r["finding_records"],0)
        missing=self.json("--base-require","two","--target-require","zero","--details",status=1)
        self.assertEqual(missing["findings"],[
            {"code":"missing_required_base_quantity","group":"PRIVATE_KEY","quantity":"two"},
            {"code":"missing_required_target_quantity","group":"PRIVATE_KEY","quantity":"zero"},
        ])

    def test_presence_blank_and_missing_required_are_distinct_without_phantom_groups(self):
        self.write({"PRIVATE_KEY_base_only":{"one":"x"},
                    "PRIVATE_KEY_both":{"other":"\t","few":"x"}},
                   {"PRIVATE_KEY_target_only":{"one":"x"},
                    "PRIVATE_KEY_both":{"other":" ","many":"x"}})
        r=self.json("--base-require","one","--target-require","many","--details",status=1)
        self.assertEqual(r["finding_counts"],{
            "missing_group":1,"extra_group":1,"missing_required_base_quantity":2,
            "missing_required_target_quantity":2,"blank_base_item":1,"blank_target_item":1,
            "placeholder_mismatch":0})
        self.assertEqual(r["placeholder_coverage"],{"shared_items":1,"checked":0,
            "skipped_unsupported":0,"skipped_blank":1,"not_checked_disabled":0})
        self.assertEqual(r["findings"],[
            {"code":"missing_group","group":"PRIVATE_KEY_base_only","quantity":None},
            {"code":"missing_required_base_quantity","group":"PRIVATE_KEY_base_only","quantity":"other"},
            {"code":"missing_required_base_quantity","group":"PRIVATE_KEY_both","quantity":"one"},
            {"code":"blank_base_item","group":"PRIVATE_KEY_both","quantity":"other"},
            {"code":"blank_target_item","group":"PRIVATE_KEY_both","quantity":"other"},
            {"code":"extra_group","group":"PRIVATE_KEY_target_only","quantity":None},
            {"code":"missing_required_target_quantity","group":"PRIVATE_KEY_target_only","quantity":"many"},
            {"code":"missing_required_target_quantity","group":"PRIVATE_KEY_target_only","quantity":"other"},
        ])

    def test_printf_same_group_and_quantity_only_and_coverage(self):
        self.write({
            "PRIVATE_KEY_a":{"one":"%d thing","other":"%s %d","few":"%s %1$d","many":" "},
            "PRIVATE_KEY_b":{"other":"%1$s %2$d"},
            "PRIVATE_KEY_c":{"other":"plain"},
            "PRIVATE_KEY_d":{"other":"%1$d %1$d"},
        },{
            "PRIVATE_KEY_a":{"two":"%s","other":"%2$d %1$s","few":"%s","many":"%s"},
            "PRIVATE_KEY_b":{"other":"%2$d %1$s"},
            "PRIVATE_KEY_c":{"other":"plain translation"},
            "PRIVATE_KEY_d":{"other":"%1$d"},
        })
        r=self.json("--placeholders","printf","--details",status=1)
        self.assertEqual(r["placeholder_coverage"],{"shared_items":6,"checked":4,
            "skipped_unsupported":1,"skipped_blank":1,"not_checked_disabled":0})
        self.assertEqual(r["findings"],[
            {"code":"blank_base_item","group":"PRIVATE_KEY_a","quantity":"many"},
            {"code":"placeholder_mismatch","group":"PRIVATE_KEY_d","quantity":"other"},
        ])
        off=self.json("--placeholders","none",status=1)
        self.assertEqual(off["finding_counts"]["placeholder_mismatch"],0)
        self.assertEqual(off["placeholder_coverage"]["not_checked_disabled"],5)
        # No matching category means no inferred token signature comparison.
        self.assertEqual(r["base_only_items"],1)
        self.assertEqual(r["target_only_items"],1)

    def test_deterministic_group_category_option_order_and_privacy(self):
        b={"z":{"two":"%d","other":"x"},"PRIVATE_KEY":{"other":"PRIVATE_COPY","one":"%d"}}
        a={"PRIVATE_KEY":{"other":"different","one":"%s"},"z":{"other":"x","few":"%s"}}
        self.write(b,a)
        args=self.args("--base-require","two","--base-require","other",
                       "--target-require","few","--target-require","other",
                       "--placeholders","printf","--output","json","--details")
        r=self.run_raw(args)
        self.write({k:dict(reversed(tuple(v.items()))) for k,v in reversed(tuple(b.items()))},
                   {k:dict(reversed(tuple(v.items()))) for k,v in reversed(tuple(a.items()))})
        reordered=self.run_raw(self.args("--target-require","other","--target-require","few",
                       "--base-require","other","--base-require","two","--output","json",
                       "--placeholders","printf","--details"))
        self.assertEqual((r.returncode,r.stdout,r.stderr),(reordered.returncode,reordered.stdout,reordered.stderr))
        text=self.run_raw(self.args("--placeholders","printf"))
        explicit=self.run_raw(self.args("--placeholders","printf","--output","text"))
        self.assertEqual((text.returncode,text.stdout,text.stderr),(explicit.returncode,explicit.stdout,explicit.stderr))
        for token in PRIVATE:self.assertNotIn(token,text.stdout)
        self.assertIn(b"Quantity sets may differ",text.stdout)
        self.assertIn(b"No locale rules, fallback simulation, AAPT or runtime validation",text.stdout)

    def test_atomic_invalid_late_group_on_either_side_and_legacy_rejection(self):
        good={'PRIVATE_KEY_good':{'other':'PRIVATE_COPY'}}
        bad=b'<resources><plurals name="good"><item quantity="other">ok</item></plurals><plurals name="PRIVATE_KEY_bad"><item quantity="other">x</item><item quantity="other">y</item></plurals></resources>'
        for invalid in (self.base,self.target):
            self.write(good,good)
            invalid.write_bytes(bad)
            for out in ("text","json"):
                p=self.refused(self.args("--output",out,"--details"))
                role=b"base" if invalid==self.base else b"target"
                self.assertIn(b"error: "+role+b" plural catalog:",p.stderr)
        self.write(good,good)
        for command in ("check","check-many"):
            args=[command,"--format","android","--base",self.base]
            args.extend(("--target",self.target) if command=="check" else ("--target","ko",self.target))
            self.refused(args)
        config=self.root/"manifest.json"
        config.write_text(json.dumps({"schema_version":1,"format":"android","base":self.base.name,
                         "targets":[{"label":"ko","path":self.target.name}]}),encoding="ascii")
        self.refused(["check-manifest",config])

    def test_repeated_invalid_and_private_cli_arguments(self):
        base=self.args()
        for flags in (
            ("--base",self.target),("--target",self.base),
            ("--base-require","one","--base-require","one"),
            ("--target-require","other","--target-require","other"),
            ("--base-require","PRIVATE_ARGUMENT"),("--target-require","PRIVATE_ARGUMENT"),
            ("--output","json","--output","text"),("--output","html"),
            ("--placeholders","named"),("--placeholders","printf","--placeholders","none"),
            ("--details","--details"),("--unknown","PRIVATE_ARGUMENT"),
        ):
            self.refused(base+list(flags))
        self.refused(self.args(base=""))
        self.refused(self.args(target=""))
        self.refused(["check-plurals","--base",self.base])
        self.refused(["--unknown","check-plurals","--base","PRIVATE_PATH",
                      "--target","PRIVATE_PATH","--details"])
        self.refused(["--unknown","--","check-plurals","--base","PRIVATE_PATH",
                      "--target","PRIVATE_PATH","--details"])
        self.assertEqual(self.run_raw(["--",*base]).returncode,0)
        root_help=self.run_raw(["--help"])
        self.assertIn(b"check-plurals",root_help.stdout)
        help_result=self.run_raw(["check-plurals","--help"])
        self.assertIn(b"--base-require",help_result.stdout)

    @unittest.skipUnless(hasattr(os,"mkfifo"),"FIFO unavailable")
    def test_fifo_rejected_without_blocking(self):
        fifo=self.root/"PRIVATE_PATH fifo"
        os.mkfifo(fifo)
        p=self.refused(self.args(target=fifo))
        self.assertIn(b"regular file",p.stderr)

    def test_closed_output_retains_error_status(self):
        read_fd,write_fd=os.pipe()
        os.close(read_fd)
        with os.fdopen(write_fd,"wb",buffering=0) as stream:
            p=self.run_raw(self.args("--output","json"),stdout=stream)
        self.assertEqual(p.returncode,2)
        self.assertIn(b"error: unable to write report",p.stderr)

    def test_actual_open_read_once_each_and_no_discovery(self):
        self.write({"PRIVATE_KEY":{"one":"%d","other":"%d"}},
                   {"PRIVATE_KEY":{"other":"%d"}})
        script=r"""
import json, os, sys, runpy
from pathlib import Path
watched=json.loads(sys.argv[1]); names={os.path.normcase(os.path.abspath(p)):label for label,p in watched.items()}
root=os.path.normcase(os.path.abspath(sys.argv[2])); argv=json.loads(sys.argv[3])
counts={label:{"attempts":0,"streams":0,"reads":[],"closed":0,"audited":False,"unwrapped":0} for label in watched}
order=[];extra=[];active=None;original=Path.open
def key(p):
    return None if isinstance(p,int) else os.path.normcase(os.path.abspath(os.fsdecode(p)))
class Stream:
    def __init__(self,s,label):self.s=s;self.label=label
    def __getattr__(self,k):return getattr(self.s,k)
    def __enter__(self):self.s.__enter__();return self
    def __exit__(self,*a):
        try:return self.s.__exit__(*a)
        finally:counts[self.label]["closed"]+=int(self.s.closed)
    def read(self,*a,**kw):
        data=self.s.read(*a,**kw);counts[self.label]["reads"].append([list(a),kw,len(data)]);return data
def opened(path,*a,**kw):
    global active
    label=names.get(key(path))
    if label is None:return original(path,*a,**kw)
    assert active is None;active=label;order.append(label);counts[label]["attempts"]+=1
    try:s=original(path,*a,**kw)
    finally:active=None
    counts[label]["streams"]+=1
    return Stream(s,label)
def audit(event,args):
    if event in ("os.listdir","os.scandir"):
        if args and isinstance(args[0],(str,bytes,os.PathLike)):
            path=key(args[0])
            if path==root or path.startswith(root+os.sep):extra.append(path)
        return
    if event!="open":return
    path=key(args[0]);label=names.get(path)
    if label is not None:
        counts[label]["audited"]=True
        if active!=label:counts[label]["unwrapped"]+=1
    elif path is not None and path.startswith(root+os.sep):extra.append(path)
Path.open=opened;sys.addaudithook(audit)
sys.argv=["l10n_doctor"]+argv
try:runpy.run_module("l10n_doctor",run_name="__main__")
except SystemExit:
    print("reads:"+json.dumps({"counts":counts,"order":order,"extra":len(extra)}),file=sys.stderr)
    raise
"""
        watched={"base":str(self.base),"target":str(self.target),"unused":str(self.unused)}
        before=self.snapshot()
        argv=list(map(str,self.args("--base-require","one","--placeholders","printf","--output","json")))
        empty={"attempts":0,"streams":0,"reads":[],"closed":0,"audited":False,"unwrapped":0}
        for status,extra in ((0,[]),(2,["--base-require","one"])):
            p=subprocess.run([sys.executable,"-B","-c",script,json.dumps(watched),str(self.root),
                              json.dumps(argv+extra)],cwd=REPO,capture_output=True,timeout=30)
            self.assertEqual(p.returncode,status,p.stderr)
            data=json.loads(p.stderr.decode().split("reads:")[1])
            self.assertEqual(data["order"],["base","target"] if status==0 else [])
            self.assertEqual(data["extra"],0)
            for label,path in watched.items():
                if label=="unused" or status==2:
                    self.assertEqual(data["counts"][label],empty)
                else:
                    self.assertEqual(data["counts"][label],{"attempts":1,"streams":1,
                        "reads":[[[MAX_INPUT_BYTES+1],{},Path(path).stat().st_size]],
                        "closed":1,"audited":True,"unwrapped":0})
            if status==2:
                self.assertEqual(p.stdout,b"")
                self.assertIn(b"invalid check-plurals arguments",p.stderr)
        self.assertEqual(self.snapshot(),before)


if __name__=="__main__":
    unittest.main()
