"""Strict explicit singular gettext source reader and actual private CLI."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from l10n_doctor.gettext_po import MAX_ENTRIES, load_catalog
from l10n_doctor.parser import CatalogError, MAX_INPUT_BYTES


REPO=Path(__file__).resolve().parents[1]
PRIVATE=(b"PRIVATE_PATH",b"PRIVATE_KEY",b"PRIVATE_VALUE",b"PRIVATE_ARGUMENT",b"PRIVATE_CONTEXT",b"PRIVATE_COMMENT")


def quoted(value):
    return '"'+value.replace("\\","\\\\").replace('"','\\"').replace("\n","\\n").replace("\r","\\r").replace("\t","\\t")+'"'


def document(entries, header=None, ending="\n", header_fuzzy=False):
    lines=[]
    if header is not None:
        if header_fuzzy:lines.append("#, fuzzy")
        lines+=['msgid ""','msgstr ""']
        for line in header.splitlines(keepends=True):lines.append(quoted(line))
        lines.append("")
    for context,ident,translation,flags in entries:
        if flags:lines.append("#, "+", ".join(flags))
        if context is not None:lines.append("msgctxt "+quoted(context))
        lines+=["msgid "+quoted(ident),"msgstr "+quoted(translation),""]
    return ending.join(lines).encode("utf-8")


class GettextReader(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/"PRIVATE_PATH.po"

    def parse(self,raw,template=False):
        self.path.write_bytes(raw.encode("utf-8") if isinstance(raw,str) else raw)
        before=self.path.read_bytes(),self.path.stat().st_mtime_ns
        try:return load_catalog(self.path,template=template)
        finally:self.assertEqual((self.path.read_bytes(),self.path.stat().st_mtime_ns),before)

    def test_typed_exact_context_and_continuation_escapes(self):
        raw=(
            '# translator PRIVATE_COMMENT\r\n#, fuzzy\r\nmsgid ""\r\nmsgstr ""\r\n'
            '"Content-Type: text/plain; charset=UTF-8\\n"\r\n\r\n'
            '#. extracted\r\n#: PRIVATE_PATH:12\r\n#| msgid "previous"\r\n'
            'msgid ""\r\n"PRIVATE_KEY"\r\n" \\"quoted\\"\\n"\r\n'
            'msgstr ""\r\n"한글\\t"\r\n"slash \\\\ and CR\\r"\r\n'
            # no blank line required before next complete entry
            'msgctxt ""\r\nmsgid "PRIVATE_KEY \\"quoted\\"\\n"\r\nmsgstr "empty context"\r\n'
            'msgctxt "PRIVATE_CONTEXT"\r\nmsgid "PRIVATE_KEY \\"quoted\\"\\n"\r\nmsgstr "named context"\r\n'
            '# trailing ordinary comment\r\n'
        )
        c=self.parse(raw)
        self.assertTrue(c.header_present)
        ident='PRIVATE_KEY "quoted"\n'
        self.assertEqual(list(c.entries),[(None,ident),("",ident),("PRIVATE_CONTEXT",ident)])
        self.assertEqual(c.entries[(None,ident)].translation,"한글\tslash \\ and CR\r")
        self.assertEqual([entry.ordinal for entry in c.entries.values()],[2,3,4])
        self.assertTrue(all(not entry.fuzzy for entry in c.entries.values()))
        self.assertEqual(len(self.parse(document([(None,"a","x",()),(None,"A","x",())])).entries),2)

    def test_header_optional_first_only_and_role_specific_charset(self):
        x=self.parse(document([(None,"a","x",())]))
        self.assertFalse(x.header_present)
        self.assertEqual(x.entries[(None,"a")].ordinal,1)
        self.assertEqual(self.parse('msgid ""\nmsgstr ""\n').entries,{})
        self.assertEqual(self.parse(document([], "Content-Type: text/plain; charset=CHARSET\n",header_fuzzy=True),template=True).entries,{})
        valid='Content-Type: TEXT/PLAIN; charset="utf-8"\nLanguage: PRIVATE_VALUE\n'
        self.assertTrue(self.parse(document([],valid)).header_present)
        for header in ("Content-Type: text/plain; charset=ISO-8859-1\n",
                       "Content-Type: text/plain; charset=CHARSET\n",
                       "Content-Type: text/plain\n",
                       "Content-Type: text/plain; charset=UTF-8; extra=x\n",
                       "Content-Type text/plain; charset=UTF-8\n",
                       "Content-Type: text/plain; charset=UTF-8\ncontent-type: text/plain; charset=UTF-8\n"):
            with self.subTest(header=header),self.assertRaises(CatalogError):
                self.parse(document([],header))
        for raw in ('msgid "a"\nmsgstr "x"\n\nmsgid ""\nmsgstr ""',
                    'msgctxt ""\nmsgid ""\nmsgstr ""','msgid ""\nmsgstr ""\n\nmsgid ""\nmsgstr ""'):
            with self.subTest(raw=raw),self.assertRaises(CatalogError):self.parse(raw)

    def test_template_current_msgstr_empty_and_header_fuzzy_only(self):
        self.assertEqual(len(self.parse(document([(None,"id","",("c-format",))], "Project-Id-Version: example\n",header_fuzzy=True),template=True).entries),1)
        for value,flags in (("PRIVATE_VALUE",()),(" ",()),("",("fuzzy",))):
            with self.subTest(value=value,flags=flags),self.assertRaises(CatalogError):
                self.parse(document([(None,"PRIVATE_KEY",value,flags)]),template=True)

    def test_headerless_empty_input_comments_and_flags_without_entry_refused(self):
        for raw in ("","# translator only\n","#, fuzzy\n","msgid \"a\"\nmsgstr \"x\"\n\n#, fuzzy\n"):
            with self.subTest(raw=raw),self.assertRaises(CatalogError):self.parse(raw)

    def test_strict_syntax_unsupported_metadata_and_duplicate_identity(self):
        valid='msgid "PRIVATE_KEY"\nmsgstr "PRIVATE_VALUE"\n\n'
        bad=[
            'msgid "PRIVATE_KEY"\nmsgstr "duplicate"\n',
            'msgid ""\n"PRIVATE_KEY"\nmsgstr "duplicate"\n',
            'msgctxt "x"\nmsgctxt "y"\nmsgid "a"\nmsgstr "b"',
            'msgid "a"\nmsgid "b"\nmsgstr "c"',
            'msgid "a"\nmsgstr "b"\nmsgstr "c"',
            'msgstr "a"\nmsgid "b"',
            'msgid "a"\nmsgctxt "x"\nmsgstr "b"',
            'msgctxt "x"\nmsgstr "b"',
            'msgid "a"\n',
            'msgid "a"\n\nmsgstr "b"',
            'msgid "a"\n# comment inside\nmsgstr "b"',
            '"orphan"\nmsgid "a"\nmsgstr "b"',
            'msgid "a" "b"\nmsgstr "c"',
            'msgid"a"\nmsgstr "b"',
            'msgid "a"x\nmsgstr "b"',
            'msgid "unclosed\nmsgstr "b"',
            'msgid "a"\nmsgstr "b\\u0041"',
            'msgid "a"\nmsgstr "b\\x41"',
            'msgid "a"\nmsgstr "b\\0"',
            'msgid "a"\nmsgstr "b\\a"',
            'msgid "a"\nmsgstr "b\\q"',
            'msgid "a"\nmsgstr "b\t"',
            'msgid "a"\nmsgstr "b\x01"',
            'msgid "a"\nmsgid_plural "b"\nmsgstr[0] "c"',
            'msgid "a"\nmsgstr[0] "b"',
            '#~ msgid "PRIVATE_KEY"\n#~ msgstr "PRIVATE_VALUE"',
            '#~| msgid "previous"\nmsgid "a"\nmsgstr "b"',
            '#? PRIVATE_COMMENT\nmsgid "a"\nmsgstr "b"',
            '#, range: 1..2\nmsgid "a"\nmsgstr "b"',
            '#, PRIVATE_ARGUMENT\nmsgid "a"\nmsgstr "b"',
            '#, fuzzy,fuzzy\nmsgid "a"\nmsgstr "b"',
            '#, fuzzy,\nmsgid "a"\nmsgstr "b"',
            '#,\nmsgid "a"\nmsgstr "b"',
            'domain "PRIVATE_VALUE"\nmsgid "a"\nmsgstr "b"',
        ]
        for part in bad:
            with self.subTest(part=part[:60]),self.assertRaises(CatalogError) as e:
                self.parse(valid+part)
            for token in PRIVATE:self.assertNotIn(token.decode(),str(e.exception))
        duplicate=document([("x","a","b",()),("x","a","c",())])
        with self.assertRaisesRegex(CatalogError,"duplicate"):self.parse(duplicate)

    def test_encodings_nul_line_endings_and_supported_comment_markers(self):
        for raw in (b"\xef\xbb\xbfmsgid \"\"\nmsgstr \"\"",
                    b'msgid "a"\nmsgstr "\xff"',b'msgid "a"\nmsgstr "\xed\xa0\x80"',
                    b'msgid "\0"\nmsgstr "x"',b'msgid "a"\rmsgstr "x"',
                    'msgid "a"\nmsgstr "x"'.encode("utf-16"),
                    'msgid "a"\nmsgstr "x"'.encode("utf-16-le"),b"\xde\x12\x04\x95"):
            with self.subTest(raw=raw[:40]),self.assertRaises(CatalogError):self.parse(raw)
        c=self.parse('#\n# translator\n#. extracted\n#: path\n#| msgid_plural "old"\n'
                     '#, no-wrap, possible-c-format\n#, python-brace-format\n'
                     'msgid "x"\nmsgstr "y"')
        self.assertEqual(c.entries[(None,"x")].translation,"y")
        self.assertFalse(c.entries[(None,"x")].fuzzy)


class GettextCLI(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(prefix="l10n gettext ")
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.template=self.root/"PRIVATE_PATH messages.pot"
        self.translation=self.root/"PRIVATE_PATH translation.po"
        self.unused=self.root/"PRIVATE_PATH unused.po"
        self.unused.write_bytes(b"PRIVATE_VALUE invalid")
        self.write([(None,"id","",())],[(None,"id","text",())])

    def write(self,base,target,header=True):
        self.template.write_bytes(document(base,"Content-Type: text/plain; charset=CHARSET\nPRIVATE_VALUE: header\n" if header else None,header_fuzzy=header))
        self.translation.write_bytes(document(target,"Content-Type: text/plain; charset=UTF-8\nLanguage: PRIVATE_VALUE\n" if header else None))

    def snapshot(self):
        return {p.name:(p.read_bytes(),p.stat().st_mtime_ns,p.stat().st_mode)
                for p in self.root.iterdir() if p.is_file() and not p.is_symlink()}

    def args(self,*extra,template=None,translation=None):
        return ["check-gettext","--template",self.template if template is None else template,
                "--translation",self.translation if translation is None else translation,*extra]

    def call(self,args,stdout=subprocess.PIPE):
        before=self.snapshot()
        p=subprocess.run([sys.executable,"-B","-m","l10n_doctor",*map(str,args)],
                         cwd=REPO,stdout=stdout,stderr=subprocess.PIPE,timeout=60)
        self.assertEqual(self.snapshot(),before)
        return p

    def json(self,*extra,status=0):
        p=self.call(self.args("--output","json",*extra))
        self.assertEqual((p.returncode,p.stderr),(status,b""),p.stderr)
        for token in PRIVATE:self.assertNotIn(token,p.stdout)
        r=json.loads(p.stdout)
        self.assertEqual(r["gettext_schema_version"],1)
        self.assertEqual(r["status"],"clean" if status==0 else "findings")
        self.assertEqual(r["finding_records"],sum(r["finding_counts"].values()))
        c=r["placeholder_coverage"]
        self.assertEqual(c["shared_entries"],sum(v for k,v in c.items() if k!="shared_entries"))
        self.assertLessEqual(c["shared_entries"],min(r["template_entries"],r["translation_entries"]))
        if "--details" in extra:
            self.assertEqual(len(r["findings"]),r["finding_records"])
            self.assertTrue(all(set(f)=={"code","template_entry","translation_entry"} for f in r["findings"]))
        else:self.assertNotIn("findings",r)
        return r

    def refused(self,args):
        p=self.call(args)
        self.assertEqual(p.returncode,2,p.stdout+p.stderr)
        self.assertEqual(p.stdout,b"")
        self.assertTrue(p.stderr)
        for token in PRIVATE+(b"Traceback",):self.assertNotIn(token,p.stderr)
        return p

    def test_exact_context_identity_fuzzy_blank_extra_and_ordinal_details(self):
        ident="PRIVATE_KEY %d"
        base=[(None,ident,"",()),("",ident,"",()),("PRIVATE_CONTEXT",ident,"",()),
              (None,"PRIVATE_KEY source %1$d","",()),(None,"PRIVATE_KEY unsupported %f","",()),(None,"PRIVATE_VALUE blank","",())]
        target=[(None,ident,"%s",("fuzzy",)),("",ident,"",("fuzzy",)),
                (None,"PRIVATE_KEY source %1$d","%1$s",()),
                (None,"PRIVATE_KEY unsupported %f","%d",()),(None,"PRIVATE_VALUE blank"," ",()),
                ("stale","PRIVATE_KEY old"," ",("fuzzy",))]
        self.write(base,target)
        report=self.json("--placeholders","printf","--details",status=1)
        self.assertEqual(report["finding_counts"],{"missing_entry":1,"extra_entry":1,"blank_translation":3,
            "fuzzy_translation":3,"placeholder_mismatch":1})
        self.assertEqual(report["placeholder_coverage"],{"shared_entries":5,"checked":1,"skipped_fuzzy":2,
            "skipped_blank":1,"skipped_unsupported":1,"not_checked_disabled":0})
        self.assertEqual(report["context_entries"],{"template":2,"translation":2})
        self.assertEqual(report["findings"],[
            {"code":"fuzzy_translation","template_entry":2,"translation_entry":2},
            {"code":"blank_translation","template_entry":3,"translation_entry":3},
            {"code":"fuzzy_translation","template_entry":3,"translation_entry":3},
            {"code":"missing_entry","template_entry":4,"translation_entry":None},
            {"code":"placeholder_mismatch","template_entry":5,"translation_entry":4},
            {"code":"blank_translation","template_entry":7,"translation_entry":6},
            {"code":"extra_entry","template_entry":None,"translation_entry":7},
            {"code":"blank_translation","template_entry":None,"translation_entry":7},
            {"code":"fuzzy_translation","template_entry":None,"translation_entry":7},
        ])
        report.pop("findings")
        self.assertEqual(self.json("--placeholders","printf",status=1),report)

    def test_named_printf_none_and_fuzzy_coverage_explicit(self):
        entries=[(None,"PRIVATE_KEY {name}","",()),(None,"PRIVATE_KEY %d","",()),
                 (None,"PRIVATE_KEY %f","",()),(None,"PRIVATE_KEY two %d","",()),
                 (None,"value","",()),(None,"PRIVATE_VALUE {{literal}}","",())]
        translations=[(None,"PRIVATE_KEY {name}","{other}",()),(None,"PRIVATE_KEY %d","%s",()),
                      (None,"PRIVATE_KEY %f","%d",()),(None,"PRIVATE_KEY two %d","%s",("fuzzy",)),
                      (None,"value"," ",()),(None,"PRIVATE_VALUE {{literal}}","{{ignored}}",())]
        self.write(entries,translations,header=False)
        named=self.json("--placeholders","named",status=1)
        self.assertEqual((named["finding_counts"]["placeholder_mismatch"],named["placeholder_coverage"]["checked"]),(1,4))
        printf=self.json("--placeholders","printf",status=1)
        self.assertEqual((printf["finding_counts"]["placeholder_mismatch"],printf["placeholder_coverage"]["skipped_unsupported"]),(1,1))
        none=self.json(status=1)
        self.assertEqual(none["placeholder_coverage"],{"shared_entries":6,"checked":0,"skipped_fuzzy":1,
            "skipped_blank":1,"skipped_unsupported":0,"not_checked_disabled":4})

    def test_order_invariant_counts_default_text_and_header_only(self):
        b=[(None,"a","",()),("x","a","",()),("", "a","",())]
        t=[(None,"a","x",()),("", "a","x",()),("x","a"," ",())]
        self.write(b,t,header=False)
        r=self.json(status=1)
        self.write(list(reversed(b)),list(reversed(t)),header=False)
        self.assertEqual(self.json(status=1),r)
        x=self.call(self.args());y=self.call(self.args("--output","text"))
        self.assertEqual((x.returncode,x.stdout,x.stderr),(y.returncode,y.stdout,y.stderr))
        self.assertIn(b"Finding records: 1",x.stdout)
        for token in PRIVATE:self.assertNotIn(token,x.stdout)
        self.write([],[])
        self.assertEqual(self.json()["template_entries"],0)

    def test_late_invalid_template_or_translation_is_atomic(self):
        base=[(None,"PRIVATE_KEY","",())];target=[(None,"PRIVATE_KEY","PRIVATE_VALUE",())]
        invalids=[
            b'msgid "x"\nmsgid_plural "y"\nmsgstr[0] "a"\n',
            b'#~ msgid "old"\n#~ msgstr "PRIVATE_VALUE"\n',
            b'msgid "PRIVATE_KEY"\nmsgstr "duplicate"\n',
            b'msgid "other"\nmsgstr "bad\\q"\n',
            b'msgid "other"\n',
            b'#, unknown\nmsgid "other"\nmsgstr ""\n',
            b'msgid ""\nmsgstr ""\n',
        ]
        for role in (self.template,self.translation):
            for invalid in invalids:
                self.write(base,target)
                with role.open("ab") as f:f.write(b"\n"+invalid)
                p=self.refused(self.args("--output","json","--details"))
                self.assertIn(b"template gettext catalog" if role==self.template else b"translation gettext catalog",p.stderr)
        self.write(base,target)
        self.template.write_bytes(document([(None,"x","PRIVATE_VALUE",())]))
        self.refused(self.args("--output","json"))

    def test_invalid_arguments_regular_files_privacy_and_output_failure(self):
        a=self.args()
        for x in (a+["--template",self.template],a+["--translation",self.translation],
                  a+["--details","--details"],a+["--output","html"],a+["--placeholders","PRIVATE_ARGUMENT"],
                  a+["--placeholders","named","--placeholders","none"],a+["--unknown","PRIVATE_ARGUMENT"],
                  self.args(template=""),self.args(translation=""),["check-gettext","--template",self.template],
                  ["--unknown",*a],["--unknown","--",*a],["-Q",*a],
                  self.args(translation=self.root/"PRIVATE_PATH missing"),self.args(template=self.root)):
            self.refused(x)
        self.assertEqual(self.call(["--",*a]).returncode,0)
        self.assertIn(b"check-gettext",self.call(["--help"]).stdout)
        self.assertIn(b"--translation",self.call(["check-gettext","--help"]).stdout)
        rd,wr=os.pipe();os.close(rd)
        with os.fdopen(wr,"wb",buffering=0) as out:p=self.call(self.args("--output","json"),stdout=out)
        self.assertEqual((p.returncode,p.stderr.splitlines()),(2,[b"error: unable to write report"]))
        link=self.root/"PRIVATE_PATH link.po"
        try:link.symlink_to(self.translation)
        except (OSError,NotImplementedError):return
        self.assertEqual(self.call(self.args(translation=link)).returncode,0)

    @unittest.skipUnless(hasattr(os,"mkfifo"),"FIFO unavailable")
    def test_fifo_refused_without_waiting(self):
        fifo=self.root/"PRIVATE_PATH fifo"
        os.mkfifo(fifo)
        self.assertIn(b"regular file",self.refused(self.args(translation=fifo)).stderr)

    def test_exact_file_byte_and_current_entry_limits(self):
        prefix=b'msgid ""\nmsgstr ""\n\n# '
        self.template.write_bytes(prefix+b"x"*(MAX_INPUT_BYTES-len(prefix)))
        self.translation.write_bytes(b'msgid ""\nmsgstr ""\n')
        self.assertEqual(self.json()["template_entries"],0)
        with self.template.open("ab") as f:f.write(b"x")
        self.assertIn(b"4 MiB",self.refused(self.args()).stderr)
        base=[(None,f"key{i}","",()) for i in range(MAX_ENTRIES)]
        target=[(None,f"key{i}","x",()) for i in range(MAX_ENTRIES)]
        self.write(base,target)
        self.assertEqual(self.json()["template_entries"],MAX_ENTRIES)
        with self.translation.open("ab") as f:f.write(b'\nmsgid "extra"\nmsgstr "x"\n')
        self.assertIn(b"20000",self.refused(self.args()).stderr)
        self.write(base,target)
        with self.template.open("ab") as f:f.write(b'\nmsgid "extra"\nmsgstr ""\n')
        self.assertIn(b"20000",self.refused(self.args()).stderr)

    def test_actual_one_bounded_stream_each_and_invalid_args_no_reads(self):
        self.write([(None,"PRIVATE_KEY","",())],[(None,"PRIVATE_KEY","PRIVATE_VALUE",())])
        script=r"""
import json,os,sys,runpy
from pathlib import Path
watched=json.loads(sys.argv[1]);root=os.path.normcase(os.path.abspath(sys.argv[2]))
names={os.path.normcase(os.path.abspath(p)):label for label,p in watched.items()}
def key(p):return None if isinstance(p,int) else os.path.normcase(os.path.abspath(os.fsdecode(p)))
records=[];unexpected=[];active=None;original=Path.open
class Stream:
    def __init__(self,s,label):self.s=s;self.label=label
    def __getattr__(self,k):return getattr(self.s,k)
    def __enter__(self):self.s.__enter__();return self
    def __exit__(self,*a):
        try:return self.s.__exit__(*a)
        finally:records.append([self.label,"close",self.s.closed])
    def read(self,*a,**kw):
        data=self.s.read(*a,**kw);records.append([self.label,"read",list(a),kw,len(data)]);return data
def opened(path,*a,**kw):
    global active
    label=names.get(key(path))
    if label is None:return original(path,*a,**kw)
    assert active is None;active=label
    try:s=original(path,*a,**kw)
    finally:active=None
    records.append([label,"stream"]);return Stream(s,label)
def audit(event,args):
    if event not in ("open","os.listdir","os.scandir"):return
    if not args or not isinstance(args[0],(str,bytes,os.PathLike)):return
    p=key(args[0]);label=names.get(p)
    if event=="open" and label is not None:
        if active!=label:unexpected.append("unwrapped")
    elif p==root or p.startswith(root+os.sep):unexpected.append(event)
Path.open=opened;sys.addaudithook(audit)
sys.argv=["l10n_doctor"]+json.loads(sys.argv[3])
try:runpy.run_module("l10n_doctor",run_name="__main__")
except SystemExit:
    print("actual:"+json.dumps([records,unexpected]),file=sys.stderr);raise
"""
        watched={"template":str(self.template),"translation":str(self.translation),"unused":str(self.unused)}
        original=self.snapshot()
        a=list(map(str,self.args("--output","json")))
        for status,extra in ((0,[]),(2,["--details","--details"])):
            p=subprocess.run([sys.executable,"-B","-c",script,json.dumps(watched),str(self.root),json.dumps(a+extra)],
                             cwd=REPO,capture_output=True,timeout=30)
            self.assertEqual(p.returncode,status,p.stderr)
            records,unexpected=json.loads(p.stderr.decode().split("actual:")[1])
            expected=[]
            if status==0:
                for label,path in (("template",self.template),("translation",self.translation)):
                    expected += [[label,"stream"],[label,"read",[MAX_INPUT_BYTES+1],{},path.stat().st_size],[label,"close",True]]
            self.assertEqual(records,expected)
            self.assertEqual(unexpected,[])
            if status==2:self.assertEqual(p.stdout,b"")
        self.assertEqual(original,self.snapshot())


if __name__=="__main__":
    unittest.main()
