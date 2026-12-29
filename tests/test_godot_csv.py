"""Strict Godot CSV subset and real read-only locale-column CLI contracts."""

import csv
import io
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from l10n_doctor.godot_csv import _records, build_report, MAX_COLUMNS, MAX_DETAILS, MAX_ROWS, MAX_TARGETS
from l10n_doctor.parser import CatalogError, MAX_INPUT_BYTES


REPO = Path(__file__).resolve().parents[1]
PRIVATE = (b"PRIVATE_PATH", b"PRIVATE_KEY", b"PRIVATE_VALUE", b"PRIVATE_ARGUMENT")


def table(header, rows, ending="\n"):
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator=ending)
    writer.writerow(header)
    writer.writerows(rows)
    return out.getvalue().encode("utf-8")


class CsvReaderContract(unittest.TestCase):
    def test_strict_records_exact_decoding_against_stdlib_writer(self):
        rng = random.Random(20261229)
        values = ["", " ", "plain", "한글", "a,b", '"literal quote"', 'a""b', "a\nb",
                  "a\r\nb", "tabs\tand text", "=1+2", "😀"]
        for ending in ("\n", "\r\n"):
            rows = [["keys, title", "en", "ko", "_comment"]]
            rows += [[f"key{i}", *[rng.choice(values) for _ in range(3)]] for i in range(100)]
            raw = table(rows[0], rows[1:], ending)
            self.assertEqual(list(_records(raw.decode("utf-8"))), rows)
            self.assertEqual(list(_records(raw.decode("utf-8")[:-len(ending)])), rows)
        self.assertEqual(list(_records("x,y,")), [["x", "y", ""]])
        self.assertEqual(list(_records('""')), [[""]])
        self.assertEqual(list(_records('""""')), [['"']])

    def test_invalid_quoting_newlines_and_column_bound(self):
        bad = ("", 'id,a,b"', '"id,a,b', 'id,"a"x,b', 'id,a,"b" ',
               'id,a, "b"', 'id,a,"""', 'id,a,b\r', 'id,"a\rb",c', 'id,a,\x00',
               ",".join([""]*(MAX_COLUMNS+1)))
        for raw in bad:
            with self.subTest(raw=raw[:45]), self.assertRaises(CatalogError):
                list(_records(raw))
        self.assertEqual(len(next(_records(",".join([""]*MAX_COLUMNS)))), MAX_COLUMNS)


class GodotCSVCLI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="l10n godot csv ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.path = self.root/"PRIVATE_PATH localization.csv"
        self.unused = self.root/"PRIVATE_PATH ignored.csv"
        self.unused.write_bytes(b"PRIVATE_VALUE invalid")
        self.write(["keys","en","ko"], [("id","base","target")])

    def write(self, header, rows, ending="\n"):
        self.path.write_bytes(table(header, rows, ending))

    def snapshot(self):
        return {p.name:(p.read_bytes(),p.stat().st_mtime_ns,p.stat().st_mode)
                for p in self.root.iterdir() if p.is_file() and not p.is_symlink()}

    def call(self, args, stdout=subprocess.PIPE):
        before=self.snapshot()
        p=subprocess.run([sys.executable,"-B","-m","l10n_doctor",*map(str,args)],
                         cwd=REPO,stdout=stdout,stderr=subprocess.PIPE,timeout=60)
        self.assertEqual(self.snapshot(),before)
        return p

    def args(self,*extra,path=None,base="en",targets=("ko",)):
        args=["check-godot-csv","--file",self.path if path is None else path,"--base-locale",base]
        for target in targets:args+=["--target-locale",target]
        return args+list(extra)

    def json(self,*extra,status=0,targets=("ko",),base="en"):
        p=self.call(self.args("--output","json",*extra,targets=targets,base=base))
        self.assertEqual((p.returncode,p.stderr),(status,b""),p.stderr)
        for token in PRIVATE:self.assertNotIn(token,p.stdout)
        r=json.loads(p.stdout)
        self.assertEqual(r["godot_csv_schema_version"],1)
        self.assertEqual(r["status"],"clean" if status==0 else "findings")
        self.assertEqual(r["finding_records"],sum(r["finding_counts"].values()))
        self.assertEqual(r["target_count"],len(r["targets"]))
        self.assertEqual(r["finding_records"],r["finding_counts"]["blank_base_cell"]+sum(t["finding_records"] for t in r["targets"]))
        for key in r["placeholder_coverage"]:
            self.assertEqual(r["placeholder_coverage"][key],sum(t["placeholder_coverage"][key] for t in r["targets"]))
        for target in r["targets"]:
            self.assertEqual(target["finding_records"],sum(target["finding_counts"].values()))
            cov=target["placeholder_coverage"]
            self.assertEqual(cov["comparisons"],r["data_rows"])
            self.assertEqual(cov["comparisons"],sum(v for k,v in cov.items() if k!="comparisons"))
        if "--details" in extra:
            self.assertEqual(len(r["findings"]),r["finding_records"])
            self.assertTrue(all(set(row)=={"row","locale","code"} for row in r["findings"]))
        else:self.assertNotIn("findings",r)
        return r

    def refused(self,args):
        p=self.call(args)
        self.assertEqual(p.returncode,2,p.stdout+p.stderr)
        self.assertEqual(p.stdout,b"")
        self.assertTrue(p.stderr)
        for token in PRIVATE+(b"Traceback",):self.assertNotIn(token,p.stderr)
        return p

    def test_real_examples_and_logical_rows_with_multiline_key_copy(self):
        # The key itself may be a source-language sentence. No keys or text
        # (even details) should appear in output.
        self.write(["PRIVATE_VALUE, ignored","en","ko","ja","_notes"],[
            ("PRIVATE_KEY\nlong","PRIVATE_VALUE {name}","한글 {name}","PRIVATE_VALUE","PRIVATE_VALUE"),
            ("next","x\nline"," ","x","formula =1+2"),
            ("case"," ","x","","comment"),
            ("Case","x","x","x",""),
        ])
        target=("ko","ja")
        details=self.json("--placeholders","named","--details",status=1,targets=target)
        self.assertEqual(details["finding_counts"],{"blank_base_cell":1,"blank_target_cell":2,"placeholder_mismatch":1})
        self.assertEqual(details["findings"],[
            {"row":2,"locale":"ja","code":"placeholder_mismatch"},
            {"row":3,"locale":"ko","code":"blank_target_cell"},
            {"row":4,"locale":"en","code":"blank_base_cell"},
            {"row":4,"locale":"ja","code":"blank_target_cell"},
        ])
        self.assertEqual(details["placeholder_coverage"],{"comparisons":8,"checked":5,"skipped_blank":3,
            "skipped_unsupported":0,"not_checked_disabled":0})
        details.pop("findings")
        self.assertEqual(self.json("--placeholders","named",status=1,targets=target),details)

    def test_explicit_printf_named_skip_and_both_blank_semantics(self):
        self.write(["keys","en","ko","_note"],[
            ("a","%d","%s",""),("b","%1$d %2$s","%2$s %1$d",""),
            ("c","%f","%d",""),("d","","",""),("e","x"," ",""),
            ("f"," ","x",""),("g","%%","%%",""),("h","{name}","{other}",""),
        ])
        printf=self.json("--placeholders","printf","--details",status=1)
        self.assertEqual(printf["finding_counts"],{"blank_base_cell":2,"blank_target_cell":2,"placeholder_mismatch":1})
        self.assertEqual(printf["placeholder_coverage"],{"comparisons":8,"checked":4,"skipped_blank":3,
            "skipped_unsupported":1,"not_checked_disabled":0})
        named=self.json("--placeholders","named",status=1)
        self.assertEqual(named["finding_counts"]["placeholder_mismatch"],1)
        none=self.json(status=1)
        self.assertEqual(none["finding_counts"]["placeholder_mismatch"],0)
        self.assertEqual(none["placeholder_coverage"],{"comparisons":8,"checked":0,"skipped_blank":3,
            "skipped_unsupported":0,"not_checked_disabled":5})

    def test_unselected_values_and_comments_never_compared_header_order_and_default_text(self):
        header=["keys","en","ko","ja","fr","_notes"]
        rows=[("a","%d","%s","%d","PRIVATE_VALUE %f","PRIVATE_VALUE\ncomment"),
              ("b","x","x","x"," ","=1+2")]
        self.write(header,rows)
        flags=("--placeholders","printf","--details")
        a=self.call(self.args("--output","json",*flags,targets=("ja","ko")))
        self.assertEqual(a.returncode,1)
        new_order=[0,4,5,3,2,1]
        other_header=[header[i] for i in new_order]
        other_rows=[[r[i] for i in new_order] for r in rows]
        other_rows[0][1]="unselected entirely different"
        other_rows[1][2]="changed note"
        self.write(other_header,other_rows,"\r\n")
        b=self.call(self.args("--output","json",*flags,targets=("ko","ja")))
        self.assertEqual((a.returncode,a.stdout,a.stderr),(b.returncode,b.stdout,b.stderr))
        default=self.call(self.args("--placeholders","printf",targets=("ko","ja")))
        explicit=self.call(self.args("--placeholders","printf","--output","text",targets=("ja","ko")))
        self.assertEqual((default.returncode,default.stdout,default.stderr),(explicit.returncode,explicit.stdout,explicit.stderr))
        self.assertIn(b"Finding records: 1",default.stdout)
        self.assertIn(b"Original keys, values",default.stdout)
        for t in PRIVATE:self.assertNotIn(t,default.stdout)

    def test_header_only_valid_case_sensitive_key_and_exact_selection(self):
        self.write(["","en-US","ko_KR","_"],[])
        self.assertEqual(self.json(targets=("ko_KR",),base="en-US")["data_rows"],0)
        self.write(["ignored","en-US","ko_KR","_"],[("key","x","x",""),("Key","x","x","")])
        self.assertEqual(self.json(targets=("ko_KR",),base="en-US")["data_rows"],2)
        self.refused(self.args(base="en-us",targets=("ko_KR",)))
        self.refused(self.args(base="en-US",targets=("KO_KR",)))

    def test_structural_validation_even_late_unselected_columns_and_metadata(self):
        invalids=[
            b"", b"keys,en\n", b"keys,en,ko\nPRIVATE_KEY,base\n",
            b"keys,en,ko\nPRIVATE_KEY,a,b,c\n",
            b"keys,en,ko\nPRIVATE_KEY,a,b\nPRIVATE_KEY,c,d\n",
            b'keys,en,ko\nPRIVATE_KEY,a,b\n"PRIVATE_KEY",c,d\n',
            b"keys,en,ko\n,a,b\n",b"keys,en,ko\n  ,a,b\n",
            b"keys,en,ko\n?pluralrule,a,b\n",b"keys,en,ko,?plural\na,b,c,d\n",
            b"keys,en,ko,?context\na,b,c,d\n",b"keys,en,ko,?PRIVATE_ARGUMENT\na,b,c,d\n",
            b"keys,en,EN,ko\na,b,c,d\n",b"keys,en,ko,_notes,_NOTES\na,b,c,d,e\n",
            b"keys,en,ko,\na,b,c,d\n",b"keys,en,ko,PRIVATE_ARGUMENT!\na,b,c,d\n",
            b"keys,en,ko,fr\nvalid,x,x,x\nlate,a,b,broken\"text\n",
            b'keys,en,ko,_notes\nvalid,x,x,x\nlate,a,b,"hidden"more\n',
            b'keys,en,ko,fr\nvalid,x,x,x\nlate,a,b,"unclosed',
            b"keys,en,ko\na,b,c\n\n",b"keys,en,ko\ra,b,c\r",
            b"keys,en,ko\na,b,\x00\n",b"\xef\xbb\xbfkeys,en,ko\n",
            b"keys,en,ko\na,b,\xff\n",b"keys,en,ko\na,b,\xed\xa0\x80\n",
            "keys,en,ko".encode("utf-16"), "keys,en,ko".encode("utf-16-le"),
            b"keys;en;ko\nkey;a;b\n",
        ]
        for raw in invalids:
            self.path.write_bytes(raw)
            with self.subTest(raw=raw[:70]):
                self.refused(self.args("--output","json","--details"))
        # Valid header but unselected/comment copy can contain formulas
        # and unsupported placeholders as literal text; never evaluated.
        self.write(["keys","en","ko","fr","_notes"],[("a","x","x","=1+2","{invalid:placeholder}")])
        self.assertEqual(self.json("--placeholders","named")["finding_records"],0)

    def test_invalid_arguments_atomic_private_and_regular_inputs(self):
        base=self.args()
        for args in (
            base+["--file",self.path],base+["--base-locale","ko"],base+["--target-locale","KO"],
            base+["--target-locale","EN"],base+["--target-locale","PRIVATE_ARGUMENT!"],
            base+["--target-locale","_notes"],base+["--output","html"],base+["--details","--details"],
            base+["--placeholders","named","--placeholders","none"],base+["--unknown","PRIVATE_ARGUMENT"],
            self.args(path=""),self.args(base=""),self.args(targets=()),self.args(targets=tuple(f"t{i}" for i in range(65))),
            ["--unknown",*base],["--unknown","--",*base],["-Q",*base],
            self.args(path=self.root/"PRIVATE_PATH absent.csv"),self.args(path=self.root),
        ):self.refused(args)
        self.assertEqual(self.call(["--",*base]).returncode,0)
        self.assertIn(b"check-godot-csv",self.call(["--help"]).stdout)
        self.assertIn(b"--target-locale",self.call(["check-godot-csv","--help"]).stdout)
        link=self.root/"PRIVATE_PATH link.csv"
        try:link.symlink_to(self.path)
        except (OSError,NotImplementedError):return
        self.assertEqual(self.call(self.args(path=link)).returncode,0)

    @unittest.skipUnless(hasattr(os,"mkfifo"),"FIFO unavailable")
    def test_fifo_rejected_without_waiting(self):
        fifo=self.root/"PRIVATE_PATH fifo"
        os.mkfifo(fifo)
        self.assertIn(b"regular file",self.refused(self.args(path=fifo)).stderr)

    def test_exact_file_byte_limit_and_closed_report(self):
        prefix=b"keys,en,ko\nid,base,"
        self.path.write_bytes(prefix+b"x"*(MAX_INPUT_BYTES-len(prefix)))
        self.assertEqual(self.json()["data_rows"],1)
        with self.path.open("ab") as f:f.write(b"x")
        self.assertIn(b"4 MiB",self.refused(self.args("--output","json")).stderr)
        self.write(["keys","en","ko"],[("a","x","x")])
        read,write=os.pipe();os.close(read)
        with os.fdopen(write,"wb",buffering=0) as stream:
            p=self.call(self.args("--output","json"),stdout=stream)
        self.assertEqual((p.returncode,p.stderr.splitlines()),(2,[b"error: unable to write report"]))

    def test_max_rows_columns_and_targets_count_only_complete(self):
        targets=[f"l{i:02d}" for i in range(MAX_TARGETS)]
        comments=[f"_c{i:02d}" for i in range(MAX_COLUMNS-2-MAX_TARGETS)]
        header=["keys","en",*targets,*comments]
        self.write(header,[(f"k{i}","x",*([""]*(MAX_COLUMNS-2))) for i in range(MAX_ROWS)])
        self.assertLess(self.path.stat().st_size,MAX_INPUT_BYTES)
        r=self.json(status=1,targets=tuple(reversed(targets)))
        self.assertEqual((r["data_rows"],r["locale_columns"],r["comment_columns"],r["target_count"]),
                         (MAX_ROWS,MAX_TARGETS+1,len(comments),MAX_TARGETS))
        self.assertEqual(r["finding_records"],MAX_ROWS*MAX_TARGETS)
        self.assertEqual(r["placeholder_coverage"]["skipped_blank"],MAX_ROWS*MAX_TARGETS)
        with self.path.open("ab") as f:
            f.write(table(header,[("extra","x",*([""]*(MAX_COLUMNS-2)))]).split(b"\n",1)[1])
        self.assertIn(b"20000",self.refused(self.args(targets=targets)).stderr)
        self.write(header+["_extra"],[])
        self.assertIn(b"128",self.refused(self.args(targets=targets)).stderr)

    def test_detail_limit_exact_overflow_and_late_invalid_still_validated(self):
        targets=[f"l{i:02d}" for i in range(50)]
        header=["keys","en",*targets]
        rows=[(f"k{i}","x",*([""]*len(targets))) for i in range(MAX_DETAILS//len(targets))]
        self.write(header,rows)
        # Build full exact details locally, then exercise real CLI on the
        # next-record boundary. No large detail report is silently cut.
        report=build_report(self.path,"en",targets,details=True)
        self.assertEqual((report["finding_records"],len(report["findings"])),(MAX_DETAILS,MAX_DETAILS))
        self.assertEqual(report["findings"][-1],{"row":len(rows)+1,"locale":"l49","code":"blank_target_cell"})
        self.write(header,rows+[("extra","x",*([""]*len(targets)))])
        refused=self.refused(self.args("--details","--output","json",targets=targets))
        self.assertIn(b"100000",refused.stderr)
        aggregate=self.json(status=1,targets=tuple(targets))
        self.assertEqual(aggregate["finding_records"],MAX_DETAILS+len(targets))
        with self.path.open("ab") as f:f.write(b"bad,record\n")
        self.assertIn(b"wrong number of fields",self.refused(self.args("--details",targets=targets)).stderr)

    def test_actual_one_bounded_stream_and_invalid_selection_reads_none(self):
        self.write(["keys","en","ko","fr","_notes"],[("PRIVATE_KEY","%d","%d","PRIVATE_VALUE","PRIVATE_VALUE")])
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
        watched={"selected":str(self.path),"unused":str(self.unused)}
        original=self.snapshot()
        args=list(map(str,self.args("--placeholders","printf","--output","json")))
        for status,extra in ((0,[]),(2,["--target-locale","KO"])):
            p=subprocess.run([sys.executable,"-B","-c",script,json.dumps(watched),str(self.root),json.dumps(args+extra)],
                             cwd=REPO,capture_output=True,timeout=30)
            self.assertEqual(p.returncode,status,p.stderr)
            records,unexpected=json.loads(p.stderr.decode().split("actual:")[1])
            expected=[] if status==2 else [["selected","stream"],["selected","read",[MAX_INPUT_BYTES+1],{},self.path.stat().st_size],["selected","close",True]]
            self.assertEqual(records,expected)
            self.assertEqual(unexpected,[])
            if status==2:self.assertEqual(p.stdout,b"")
        self.assertEqual(original,self.snapshot())

    def test_detail_limits_not_dependent_on_aggregate_or_output_format(self):
        self.write(["keys","en","ko","ja"],[("a","x","",""),("b","","","")])
        with patch("l10n_doctor.godot_csv.MAX_DETAILS",4):
            # 5 findings; count-only remains complete, detail refuses.
            self.assertEqual(build_report(self.path,"en",["ko","ja"])["finding_records"],5)
            with self.assertRaisesRegex(CatalogError,"100000 finding records"):
                build_report(self.path,"en",["ko","ja"],details=True)


if __name__=="__main__":
    unittest.main()
