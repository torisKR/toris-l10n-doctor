"""Real deterministic source-only archive builds and standalone CLI parity."""

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/build_zipapp.py"
SOURCES = (
    "LICENSE",
    "l10n_doctor/__init__.py",
    "l10n_doctor/__main__.py",
    "l10n_doctor/android.py",
    "l10n_doctor/android_plurals.py",
    "l10n_doctor/apple.py",
    "l10n_doctor/batch.py",
    "l10n_doctor/cli.py",
    "l10n_doctor/formats.py",
    "l10n_doctor/gettext_po.py",
    "l10n_doctor/godot_csv.py",
    "l10n_doctor/html_report.py",
    "l10n_doctor/manifest.py",
    "l10n_doctor/mixed_cli.py",
    "l10n_doctor/parser.py",
    "l10n_doctor/plural_cli.py",
    "l10n_doctor/policy.py",
    "l10n_doctor/release_cli.py",
    "l10n_doctor/release_html.py",
)
BOOTSTRAP = b"from l10n_doctor.cli import main\n\nraise SystemExit(main())\n"
ENTRIES = sorted((*SOURCES, "__main__.py"))


def snapshot(root):
    return {p.relative_to(root).as_posix(): (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
            for p in root.rglob("*") if p.is_file() and not p.is_symlink()}


class ZipappContract(unittest.TestCase):
    calls = 0

    @classmethod
    def tearDownClass(cls):
        print(f"L10n Doctor zipapp contract: {cls.calls} actual builder/CLI/archive subprocesses.")

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="l10n-zipapp-private-")
        self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name).resolve()
        self.caller=self.base/"caller space"
        self.output=self.base/"output space"
        self.caller.mkdir()
        self.output.mkdir()
        self.index=0
        self.env=dict(os.environ)
        self.env.pop("PYTHONPATH",None)

    def process(self,args,cwd=None):
        type(self).calls+=1
        p=subprocess.run(args,cwd=cwd or self.caller,env=self.env,capture_output=True,timeout=30)
        return p.returncode,p.stdout,p.stderr

    def build(self,path,script=SCRIPT):
        return self.process([sys.executable,"-B",str(script),f"--output={path}"])

    def successful(self,path,script=SCRIPT):
        self.assertEqual((0,b"",b""),self.build(path,script))
        target=Path(path)
        if not target.is_absolute():
            target=self.caller/target
        self.assertTrue(target.is_file())
        return target

    def refuse(self,path,script=SCRIPT,expected=None):
        result=self.build(path,script)
        self.assertEqual((2,b""),result[:2],result[2])
        self.assertNotIn(b"PRIVATE_PATH",result[2])
        self.assertNotIn(b"PRIVATE_COPY",result[2])
        self.assertNotIn(str(self.base).encode("utf-8"),result[2])
        self.assertNotIn(b"Traceback",result[2])
        if expected is not None:self.assertIn(expected,result[2])
        return result

    def donor(self):
        self.index+=1
        root=self.base/f"source-{self.index}"
        for name in ("scripts/build_zipapp.py",*SOURCES):
            dest=root/name
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ROOT/name,dest)
        return root

    def verify_archive(self,path,source=ROOT):
        with zipfile.ZipFile(path) as archive:
            self.assertEqual(ENTRIES,archive.namelist())
            self.assertIsNone(archive.testzip())
            self.assertEqual(b"",archive.comment)
            for info in archive.infolist():
                self.assertEqual((1980,1,1,0,0,0),info.date_time)
                self.assertEqual(zipfile.ZIP_STORED,info.compress_type)
                self.assertEqual(3,info.create_system)
                self.assertEqual((20,20),(info.create_version,info.extract_version))
                self.assertEqual((stat.S_IFREG|0o644)<<16,info.external_attr)
                self.assertEqual((0,0,b"",b""),(info.internal_attr,info.flag_bits,info.extra,info.comment))
                expected=BOOTSTRAP if info.filename=="__main__.py" else (source/info.filename).read_bytes()
                self.assertEqual(expected,archive.read(info))
                self.assertEqual(len(expected),info.file_size)
                self.assertEqual(info.file_size,info.compress_size)

    def test_exact_allowlist_archive_metadata_and_repeatable_bytes(self):
        # The builder's output list is explicit, but the test checks that it
        # still covers the complete set of current runtime source modules.
        actual=sorted("l10n_doctor/"+p.name for p in (ROOT/"l10n_doctor").glob("*.py"))
        self.assertEqual(sorted(n for n in SOURCES if n.startswith("l10n_doctor/")),actual)
        original=snapshot(ROOT/"l10n_doctor")
        a=self.successful(self.output/"first.pyz")
        b=self.successful(self.output/"second.pyz")
        self.assertEqual(a.read_bytes(),b.read_bytes())
        self.verify_archive(a)
        self.verify_archive(b)
        self.assertEqual(original,snapshot(ROOT/"l10n_doctor"))
        self.assertEqual(["first.pyz","second.pyz"],sorted(p.name for p in self.output.iterdir()))

    def test_no_unlisted_private_files_and_source_mtime_independence(self):
        root=self.donor()
        (root/"l10n_doctor"/"PRIVATE_PATH_unused.json").write_bytes(b"PRIVATE_COPY_NOT_ALLOWED")
        (root/"l10n_doctor"/"__pycache__").mkdir()
        (root/"l10n_doctor"/"__pycache__"/"unused.pyc").write_bytes(b"PRIVATE_COPY_BYTECODE")
        (root/"examples").mkdir()
        (root/"examples"/"PRIVATE_PATH_listing.json").write_bytes(b"PRIVATE_COPY_EXAMPLE")
        original=self.successful(self.output/"original.pyz")
        for name in SOURCES:
            os.utime(root/name,(1_234_567_890,1_234_567_890))
        before=snapshot(root)
        b=self.successful(self.output/"donor.pyz",root/"scripts/build_zipapp.py")
        self.assertEqual(original.read_bytes(),b.read_bytes())
        self.verify_archive(b,root)
        self.assertNotIn(b"PRIVATE_COPY",b.read_bytes())
        self.assertEqual(before,snapshot(root))

    def test_run_standalone_after_donor_removed_all_current_cli_modes(self):
        donor = self.donor()
        archive = self.successful(self.output / "standalone.pyz", donor/"scripts/build_zipapp.py")
        shutil.rmtree(donor)
        self.assertFalse(donor.exists())
        shutil.copytree(ROOT/"examples", self.caller/"examples")
        invalid = self.caller/"PRIVATE_PATH_invalid"
        invalid.write_bytes(b"{PRIVATE_COPY")
        before = snapshot(self.caller)
        examples = self.caller/"examples"
        paths = {
            "json": [examples/s for s in ("en.json","ko.json","ko-fixed.json")],
            "android": [examples/"android"/f/"strings.xml" for f in ("values","values-ko","values-ko-fixed")],
            "apple": [examples/"apple"/f/"Localizable.strings" for f in ("en.lproj","ko.lproj","ko-fixed.lproj")],
        }
        calls = [["--help"], ["-h"], ["--version"], [], ["bad-command"],
                 ["check"], ["check-many"], ["check-manifest"], ["check-plurals"], ["check-android-mixed"], ["check-godot-csv"], ["check-gettext"], ["compare-release"]]
        for fmt, (base, draft, clean) in paths.items():
            for target in (draft, clean, invalid):
                for out in (None, "json", "text"):
                    args=["check","--format",fmt,"--base",str(base),"--target",str(target),
                          "--placeholders","named" if fmt=="json" else "printf","--show-placeholder-coverage"]
                    calls.append(args + ([] if out is None else ["--output",out]))
            for target in (draft, clean, invalid):
                for out in (None, "json", "html"):
                    args=["check-many","--format",fmt,"--base",str(base),
                          "--target","a",str(clean),"--target","z",str(target),"--placeholders","printf"]
                    calls.append(args + ([] if out is None else ["--output",out]))
            manifest = (examples if fmt=="json" else examples/fmt)/"check-manifest.json"
            for out in (None, "json", "html"):
                calls.append(["check-manifest",str(manifest)] + ([] if out is None else ["--output",out]))
            calls.append(["--","check","--format",fmt,"--base",str(base),"--target",str(clean)])
            for after in (draft, clean, invalid):
                for gate in ("after","new-or-changed"):
                    for output in ("json","html"):
                        calls.append(["compare-release","--format",fmt,
                                      "--before-base",str(base),"--before-target",str(draft),
                                      "--after-base",str(base),"--after-target",str(after),
                                      "--placeholders","named" if fmt=="json" else "printf",
                                      "--fail-on",gate,"--output",output])
        for command, folder, name in (("check-plurals","plurals","plurals.xml"),
                                       ("check-android-mixed","android-mixed","strings.xml")):
            base,draft,clean = [examples/folder/f/name for f in ("values","values-ko","values-ko-fixed")]
            for target in (draft, clean, invalid):
                for output in (None,"json"):
                    for details in (False,True):
                        calls.append([command,"--base",str(base),"--target",str(target),
                                      "--base-require","one","--placeholders","printf"]+
                                     ([] if output is None else ["--output",output])+
                                     (["--details"] if details else []))
            calls.append([command,"--help"])
            calls.append([command,"--base",str(base),"--target",str(clean),"--output","html"])
            calls.append(["--",command,"--base",str(base),"--target",str(clean)])
        for path in (examples/"godot/translations.csv",examples/"godot/translations-fixed.csv",invalid):
            for output in (None,"json"):
                for details in (False,True):
                    calls.append(["check-godot-csv","--file",str(path),"--base-locale","en",
                                  "--target-locale","ko","--target-locale","ja","--placeholders","named"]+
                                 ([] if output is None else ["--output",output])+
                                 (["--details"] if details else []))
        calls.extend([["check-godot-csv","--help"],
                      ["check-godot-csv","--file",str(examples/"godot/translations.csv"),
                       "--base-locale","en","--target-locale","ko","--output","html"],
                      ["check-godot-csv","--file",str(examples/"godot/translations.csv"),
                       "--base-locale","en","--target-locale","PRIVATE_ARGUMENT!"]])
        for path in (examples/"gettext/ko.po",examples/"gettext/ko-fixed.po",invalid):
            for output in (None,"json"):
                for details in (False,True):
                    calls.append(["check-gettext","--template",str(examples/"gettext/messages.pot"),
                                  "--translation",str(path),"--placeholders","printf"]+
                                 ([] if output is None else ["--output",output])+
                                 (["--details"] if details else []))
        calls.extend([["check-gettext","--help"],
                      ["check-gettext","--template",str(invalid),"--translation",str(examples/"gettext/ko.po")],
                      ["check-gettext","--template",str(examples/"gettext/messages.pot"),
                       "--translation",str(examples/"gettext/ko.po"),"--output","html"]])
        calls.extend([["compare-release","--help"],
                      ["compare-release","--format","json","--before-base",str(invalid),
                       "--before-target",str(invalid),"--after-base",str(invalid),
                       "--after-target",str(invalid),"--output","html"],
                      ["--","compare-release","--help"]])
        calls.extend([["check","--help"],["check-many","--help"],["check-manifest","--help"],
                      ["--unknown","check"],["check","--format","json","--base",str(invalid),"--target",str(invalid),
                       "--unknown","PRIVATE_ARGUMENT"],["check-many","--format","json","--base",str(paths["json"][0]),
                        "--target","PRIVATE_ARGUMENT",str(invalid),"--output","bad"]])
        exits=set()
        for args in calls:
            direct=self.process([sys.executable,"-B","-m","l10n_doctor",*args],cwd=ROOT)
            portable=self.process([sys.executable,"-B",str(archive),*args],cwd=self.caller)
            self.assertEqual(direct,portable,args)
            exits.add(portable[0])
        self.assertEqual(exits,{0,1,2})
        relative_pairs=(
            ["check","--format","json","--base","examples/en.json","--target","examples/ko-fixed.json","--output","json"],
            ["check-manifest","examples/apple/check-manifest.json","--output","html"],
            ["check-android-mixed","--base","examples/android-mixed/values/strings.xml",
             "--target","examples/android-mixed/values-ko-fixed/strings.xml","--base-require","one","--output","json"],
            ["check-godot-csv","--file","examples/godot/translations.csv","--base-locale","en",
             "--target-locale","ko","--target-locale","ja","--placeholders","named","--output","json"],
            ["check-gettext","--template","examples/gettext/messages.pot","--translation","examples/gettext/ko.po",
             "--placeholders","printf","--output","json"],
            ["compare-release","--format","json","--before-base","examples/release/before-en.json",
             "--before-target","examples/release/before-ko.json","--after-base","examples/release/after-en.json",
             "--after-target","examples/release/after-ko.json","--placeholders","named",
             "--fail-on","new-or-changed","--output","json"],
            ["compare-release","--format","json","--before-base","examples/release/before-en.json",
             "--before-target","examples/release/before-ko.json","--after-base","examples/release/after-en.json",
             "--after-target","examples/release/after-ko.json","--placeholders","named",
             "--fail-on","new-or-changed","--output","html"],
        )
        for args in relative_pairs:
            direct=self.process([sys.executable,"-B","-m","l10n_doctor",*args],cwd=ROOT)
            portable=self.process([sys.executable,"-B",str(archive),*args],cwd=self.caller)
            self.assertEqual(direct,portable)
        isolated=self.process([sys.executable,"-B","-I",str(archive),"--version"],cwd=self.caller)
        self.assertEqual(self.process([sys.executable,"-B","-m","l10n_doctor","--version"],cwd=ROOT),isolated)
        self.assertEqual(before,snapshot(self.caller))

    def test_output_is_explicit_new_path_and_never_overwrites(self):
        good=self.successful(self.output/"existing.pyz")
        original=good.read_bytes()
        self.refuse(good,expected=b"already exists")
        self.assertEqual(original,good.read_bytes())
        (self.output/"directory.pyz").mkdir()
        self.refuse(self.output/"directory.pyz",expected=b"already exists")
        try:
            (self.output/"dangling.pyz").symlink_to(self.base/"missing")
        except (OSError,NotImplementedError):
            pass
        else:
            self.refuse(self.output/"dangling.pyz",expected=b"already exists")
            self.assertTrue((self.output/"dangling.pyz").is_symlink())
        for name in ("bad.zip","bad.PYZ","PRIVATE_PATH:out.pyz","con.pyz","COM1.other.pyz",
                     ".hidden.pyz","space name.pyz","a"*97+".pyz"):
            self.refuse(self.output/name,expected=b"portable .pyz filename")
        self.refuse(self.base/"PRIVATE_PATH_missing"/"new.pyz")
        file_parent=self.base/"PRIVATE_PATH_regular";file_parent.write_bytes(b"PRIVATE_COPY")
        self.refuse(file_parent/"new.pyz")
        linked_parent=self.base/"linked parent"
        try:
            linked_parent.symlink_to(self.output,target_is_directory=True)
        except (OSError,NotImplementedError):
            pass
        else:
            self.refuse(linked_parent/"new.pyz",expected=b"ordinary directory")
        command=[sys.executable,"-B",str(SCRIPT),f"--output={self.output/'new.pyz'}"]
        for args in (command+["--output=PRIVATE_PATH.pyz"],command+["--PRIVATE_PATH"],
                     [sys.executable,"-B",str(SCRIPT)]):
            result=self.process(args)
            self.assertEqual((2,b"",b"Invalid build arguments. See --help.\n"),result)
        self.assertFalse((self.output/"new.pyz").exists())
        self.assertEqual([],list(self.output.glob(".l10n-zipapp-*")))

    def test_relative_output_and_path_parent_spaces(self):
        output=self.successful("relative.pyz")
        self.assertEqual(self.caller/"relative.pyz",output)
        self.verify_archive(output)
        self.assertEqual(["relative.pyz"],[p.name for p in self.caller.iterdir()])

    def test_source_refusals_no_package_execution_or_private_read(self):
        # These are synthetic donor trees. The real source checkout is never
        # edited. Every source failure must precede output publication.
        root=self.donor()
        (root/"l10n_doctor/cli.py").unlink()
        self.refuse(self.output/"missing.pyz",root/"scripts/build_zipapp.py",b"allowlisted source")
        root=self.donor()
        (root/"l10n_doctor/cli.py").write_bytes(b"x"*(1024*1024+1))
        self.refuse(self.output/"over.pyz",root/"scripts/build_zipapp.py",b"1 MiB")
        root=self.donor()
        for name in SOURCES[:5]:
            (root/name).write_bytes(b"x"*(1024*1024))
        self.refuse(self.output/"total.pyz",root/"scripts/build_zipapp.py",b"4 MiB")
        root=self.donor()
        (root/"l10n_doctor/__init__.py").write_bytes(b'raise RuntimeError("PRIVATE_COPY")\n')
        staged=self.successful(self.output/"not-executed.pyz",root/"scripts/build_zipapp.py")
        with zipfile.ZipFile(staged) as archive:
            self.assertEqual(archive.read("l10n_doctor/__init__.py"), b'raise RuntimeError("PRIVATE_COPY")\n')
        staged.unlink()
        outside=self.base/"PRIVATE_PATH_outside.py";outside.write_bytes(b"PRIVATE_COPY")
        root=self.donor()
        source=root/"l10n_doctor/cli.py";source.unlink()
        try:
            source.symlink_to(outside)
        except (OSError,NotImplementedError):
            pass
        else:
            self.refuse(self.output/"linked.pyz",root/"scripts/build_zipapp.py",b"unlinked regular")
        root=self.donor()
        source=root/"l10n_doctor/cli.py";source.unlink()
        try:
            os.link(outside,source)
        except (OSError,NotImplementedError):
            pass
        else:
            self.refuse(self.output/"hard.pyz",root/"scripts/build_zipapp.py",b"unlinked regular")
        root=self.donor()
        other=root/"outside-package"
        (root/"l10n_doctor").rename(other)
        try:
            (root/"l10n_doctor").symlink_to(other,target_is_directory=True)
        except (OSError,NotImplementedError):
            pass
        else:
            self.refuse(self.output/"parent.pyz",root/"scripts/build_zipapp.py",b"ordinary directory")
        self.assertEqual([],list(self.output.iterdir()))

    def test_concurrent_same_output_one_winner_and_no_partial(self):
        target=self.output/"race.pyz"
        command=[sys.executable,"-B",str(SCRIPT),f"--output={target}"]
        processes=[subprocess.Popen(command,cwd=self.caller,env=self.env,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
                   for _ in range(2)]
        self.addCleanup(lambda:[p.kill() for p in processes if p.poll() is None])
        type(self).calls+=2
        outcomes=[]
        for p in processes:
            out,err=p.communicate(timeout=30)
            outcomes.append((p.returncode,out,err))
        self.assertEqual([0,2],sorted(r[0] for r in outcomes))
        self.assertIn((0,b"",b""),outcomes)
        self.assertNotIn(str(self.output).encode(),next(r for r in outcomes if r[0]==2)[2])
        self.verify_archive(target)
        self.assertEqual(["race.pyz"],[p.name for p in self.output.iterdir()])

    def test_atomic_link_failure_and_post_link_cleanup_rollback(self):
        spec=importlib.util.spec_from_file_location("l10n_zipapp_builder",SCRIPT)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        target=self.output/"fault.pyz"
        with patch.object(module.os,"link",side_effect=OSError("PRIVATE_PATH synthetic unsupported filesystem")):
            with self.assertRaisesRegex(module.BuildError,"exclusive hardlink"):
                module.publish(target,b"complete synthetic archive bytes")
        self.assertEqual([],list(self.output.iterdir()))
        real_fdopen=os.fdopen
        class ShortStream:
            def __init__(self,stream):self.stream=stream
            def __enter__(self):self.stream.__enter__();return self
            def __exit__(self,*args):return self.stream.__exit__(*args)
            def write(self,payload):return self.stream.write(payload[:3])
        def short_open(fd,*args,**kwargs):return ShortStream(real_fdopen(fd,*args,**kwargs))
        with patch.object(module.os,"fdopen",side_effect=short_open):
            with self.assertRaisesRegex(module.BuildError,"exclusive hardlink"):
                module.publish(target,b"complete synthetic archive bytes")
        self.assertEqual([],list(self.output.iterdir()))
        real_unlink=Path.unlink
        failed=[False]
        def temporary_cleanup_error(path,*args,**kwargs):
            if path.name.startswith(".l10n-zipapp-") and not failed[0]:
                failed[0]=True
                raise OSError("PRIVATE_PATH synthetic cleanup failure")
            return real_unlink(path,*args,**kwargs)
        with patch.object(Path,"unlink",temporary_cleanup_error):
            with self.assertRaisesRegex(module.BuildError,"exclusive hardlink"):
                module.publish(target,b"complete synthetic archive bytes")
        self.assertTrue(failed[0])
        self.assertEqual([],list(self.output.iterdir()))

    def test_archive_output_error_status_two(self):
        archive=self.successful(self.output/"failure.pyz")
        base=ROOT/"examples/en.json"
        target=ROOT/"examples/ko-fixed.json"
        args=["check","--format","json","--base",str(base),"--target",str(target),"--output","json"]
        outcomes=[]
        for executable in ([sys.executable,"-B","-m","l10n_doctor"],[sys.executable,"-B",str(archive)]):
            r,w=os.pipe()
            os.close(r)
            with os.fdopen(w,"wb",buffering=0) as sink:
                type(self).calls+=1
                p=subprocess.run(executable+args,cwd=ROOT,env=self.env,stdout=sink,
                                 stderr=subprocess.PIPE,timeout=30)
            outcomes.append((p.returncode,p.stderr))
        # Preserve the module's actual platform-specific stderr bytes too.
        self.assertEqual(outcomes[0],outcomes[1])
        self.assertEqual((2,[b"error: unable to write report"]),
                         (outcomes[0][0],outcomes[0][1].splitlines()))


    def test_exact_source_streams_bounded_and_no_discovery(self):
        donor=self.donor()
        (donor/"l10n_doctor/PRIVATE_PATH_ignored.py").write_bytes(b"PRIVATE_COPY")
        (donor/"private.json").write_bytes(b"PRIVATE_COPY")
        output=self.output/"audited.pyz"
        script=r"""
import json,os,sys,runpy,marshal
from pathlib import Path
root=Path(sys.argv[1]);destination=sys.argv[2]
expected=set(json.loads(sys.argv[3]));source_paths={os.path.normcase(os.path.abspath(root/p)):p for p in expected}
root_key=os.path.normcase(os.path.abspath(root));builder_key=os.path.normcase(os.path.abspath(root/"scripts/build_zipapp.py"))
records=[];active={};unexpected=[];opening=None;original_open=os.open;original_fdopen=os.fdopen
key_calls=0
def key(p):
    global key_calls
    key_calls+=1
    return None if isinstance(p,int) else os.path.normcase(os.path.abspath(os.fsdecode(p)))
def opened(path,flags,*a,**kw):
    global opening
    label=source_paths.get(key(path));opening=label
    try:fd=original_open(path,flags,*a,**kw)
    finally:opening=None
    if label is not None:
        active[fd]=label;records.append(["open",label])
    return fd
class Stream:
    def __init__(self,s,label):self.s=s;self.label=label
    def __getattr__(self,name):return getattr(self.s,name)
    def __enter__(self):self.s.__enter__();return self
    def __exit__(self,*a):
        try:return self.s.__exit__(*a)
        finally:records.append(["close",self.label,self.s.closed])
    def read(self,*a,**kw):
        data=self.s.read(*a,**kw);records.append(["read",self.label,list(a),kw,len(data)]);return data
def fdopened(fd,*a,**kw):
    stream=original_fdopen(fd,*a,**kw)
    if fd in active:return Stream(stream,active.pop(fd))
    return stream
def audit(event,args):
    # Only these documented audit events carry the paths watched here.
    # marshal.loads (and older code.__new__) carry arbitrary bytecode,
    # not a filesystem path. Windows fsdecode can reject those bytes.
    if event not in ("open","os.listdir","os.scandir"):return
    if not args or not isinstance(args[0],(str,bytes,os.PathLike)):return
    p=key(args[0])
    if event in ("os.listdir","os.scandir") and (p==root_key or p.startswith(root_key+os.sep)):
        unexpected.append(event)
    elif event=="open" and p.startswith(root_key+os.sep):
        if p in source_paths and opening!=source_paths[p]:unexpected.append("unwrapped source open")
        elif p not in source_paths and p!=builder_key:unexpected.append("unlisted open")
# Create a genuine code payload before installing the audit hook.
# Loading it does not execute the code. The explicit event also checks
# the documented bytes argument on runtimes with older audit behavior.
code=compile("owned_probe = 1","<audit probe>","exec");payload=marshal.dumps(code)
os.open=opened;os.fdopen=fdopened;sys.addaudithook(audit)
before=key_calls
sys.audit("marshal.loads",payload)
assert marshal.loads(payload).co_code==code.co_code
nonpath_decodes=key_calls-before
assert nonpath_decodes==0
if len(sys.argv)>4 and sys.argv[4]=="controls":
    # Exercise actual unlisted and unwrapped opens plus both directory
    # events; use both str and bytes paths. In a separate subprocess so
    # the builder's exact stream and no-discovery assertions stay intact.
    with open(root/"private.json","rb") as stream:stream.read(1)
    with open(os.fsencode(root/"LICENSE"),"rb") as stream:stream.read(1)
    os.listdir(os.fsencode(root))
    with os.scandir(root):pass
    # A malformed bytes argument to a relevant path event must still be
    # processed, not swallowed by the non-path classification.
    before_bad=key_calls
    try:
        sys.audit("open",os.fsencode(root)+os.fsencode(os.sep)+b"\xe3x","r",0)
    except UnicodeDecodeError:
        malformed="decode_error"
    else:
        malformed="classified"
    print(json.dumps([nonpath_decodes,records,unexpected,malformed,key_calls-before_bad]))
    sys.exit(0)
sys.argv=[str(root/"scripts/build_zipapp.py"),"--output",destination]
try:runpy.run_path(sys.argv[0],run_name="__main__")
except SystemExit:
    print(json.dumps([records,unexpected]),file=sys.stderr);raise
"""
        original=snapshot(donor)
        command=[sys.executable,"-B","-c",script,str(donor),str(output),json.dumps(SOURCES)]
        control=self.process(command+["controls"])
        self.assertEqual((0,b""),(control[0],control[2]),control[2])
        nonpath_decodes,control_records,events,malformed,malformed_calls=json.loads(control[1])
        self.assertEqual((nonpath_decodes,control_records,malformed_calls),(0,[],1))
        expected_events=["unlisted open","unwrapped source open","os.listdir","os.scandir"]
        try:
            os.fsdecode(b"\xe3x")
        except UnicodeDecodeError:
            self.assertEqual(malformed,"decode_error")
        else:
            self.assertEqual(malformed,"classified")
            expected_events.append("unlisted open")
        self.assertEqual(events,expected_events)
        self.assertFalse(output.exists())
        self.assertEqual(original,snapshot(donor))
        result=self.process(command)
        self.assertEqual((0,b""),result[:2],result[2])
        records,unexpected=json.loads(result[2])
        expected=[]
        remaining=4*1024*1024
        for path in SOURCES:
            size=(donor/path).stat().st_size
            expected += [["open",path],["read",path,[min(1024*1024,remaining)+1],{},size],["close",path,True]]
            remaining-=size
        self.assertEqual(records,expected)
        self.assertEqual(unexpected,[])
        self.assertEqual(original,snapshot(donor))
        self.verify_archive(output,donor)

    def test_exact_source_limits_and_whole_archive_refusal(self):
        root=self.donor()
        for index,name in enumerate(SOURCES):
            (root/name).write_bytes(b"x"*(1024*1024) if index<4 else b"")
        before=snapshot(root)
        built=self.successful(self.output/"exact.pyz",root/"scripts/build_zipapp.py")
        self.verify_archive(built,root)
        self.assertEqual(before,snapshot(root))
        (root/SOURCES[4]).write_bytes(b"x")
        self.refuse(self.output/"over-total.pyz",root/"scripts/build_zipapp.py",b"4 MiB")
        (root/SOURCES[4]).write_bytes(b"")
        (root/SOURCES[0]).write_bytes(b"x"*(1024*1024+1))
        self.refuse(self.output/"over-file.pyz",root/"scripts/build_zipapp.py",b"1 MiB")
        self.assertEqual(["exact.pyz"],[p.name for p in self.output.iterdir()])

    @unittest.skipUnless(hasattr(os,"mkfifo"),"FIFO unavailable")
    def test_fifo_source_refuses_without_waiting(self):
        root=self.donor()
        source=root/"l10n_doctor/cli.py"
        source.unlink()
        os.mkfifo(source)
        self.refuse(self.output/"fifo.pyz",root/"scripts/build_zipapp.py",b"unlinked regular")
        self.assertEqual([],list(self.output.iterdir()))


if __name__=="__main__":
    unittest.main()
