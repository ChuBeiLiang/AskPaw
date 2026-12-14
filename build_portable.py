"""Build an offline Windows portable bundle from the current Python/Qt install.

No account data is copied. The full app source accompanies the runtime.
"""
from pathlib import Path
import importlib.metadata as metadata
import importlib.util
import json
import os
import shutil
import struct
import subprocess
import sys
import zipfile

BASE = Path(__file__).resolve().parent
PYTHON = Path(sys.executable).parent
OUT = BASE / "release" / "AskPaw-0.2.0-Windows"
RUNTIME = OUT / "runtime"
OUT.mkdir(parents=True, exist_ok=True)
RUNTIME.mkdir(exist_ok=True)


def copy(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)


def imports(path):
    """Read PE import and delay-import DLL names, without extra packages."""
    data = path.read_bytes()
    if data[:2] != b"MZ":
        return []
    pe = struct.unpack_from("<I", data, 0x3c)[0]
    sections, optsize = struct.unpack_from("<H", data, pe+6)[0], struct.unpack_from("<H", data, pe+20)[0]
    opt = pe + 24
    is64 = struct.unpack_from("<H", data, opt)[0] == 0x20b
    directory = opt + (112 if is64 else 96)
    table = opt + optsize
    ranges = []
    for i in range(sections):
        off = table + i*40
        vsize, va, rawsize, raw = struct.unpack_from("<IIII", data, off+8)
        ranges.append((va, max(vsize, rawsize), raw))

    def offset(rva):
        for va, size, raw in ranges:
            if va <= rva < va+size:
                return raw+rva-va
        return rva

    def string(rva):
        at = offset(rva)
        return data[at:data.index(b"\x00", at)].decode("ascii")

    found = []
    rva = struct.unpack_from("<I", data, directory+8)[0]
    if rva:
        at = offset(rva)
        while any(data[at:at+20]):
            found.append(string(struct.unpack_from("<I", data, at+12)[0]))
            at += 20
    rva = struct.unpack_from("<I", data, directory+13*8)[0]
    if rva:
        at = offset(rva)
        while any(data[at:at+32]):
            attrs, name = struct.unpack_from("<II", data, at)
            if attrs & 1:
                found.append(string(name))
            at += 32
    return found


print("Copying interpreter and application...", flush=True)
for filename in ["python.exe", "pythonw.exe", "python3.dll", "python312.dll", "vcruntime140.dll", "vcruntime140_1.dll"]:
    source = PYTHON / filename
    if source.exists():
        copy(source, RUNTIME / filename)
for filename in ["main.py", "requirements.txt", "README.md", "DEPLOY.md", "LICENSE", "THIRD_PARTY.md", "Start.cmd"]:
    if (BASE/filename).exists():
        copy(BASE/filename, OUT/filename)
shutil.copytree(BASE/"askpaw", OUT/"askpaw", dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
shutil.copytree(BASE/"tests", OUT/"tests", dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
for filename in ["build_portable.py", "Launcher.cs"]:
    copy(BASE/filename, OUT/filename)

print("Bundling Python standard library...", flush=True)
stdlib = PYTHON/"Lib"
allowed = set(sys.stdlib_module_names) | {"encodings", "importlib", "collections", "concurrent", "ctypes", "email", "http", "urllib", "xml", "logging", "json", "unittest", "multiprocessing", "asyncio", "venv", "wsgiref", "xmlrpc"}
with zipfile.ZipFile(RUNTIME/"python312.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
    for path in stdlib.rglob("*.py"):
        relative = path.relative_to(stdlib)
        if relative.parts[0].removesuffix(".py") not in allowed:
            continue
        if any(x in {"__pycache__", "test", "tests", "idle_test"} for x in relative.parts):
            continue
        archive.write(path, relative.as_posix())
(RUNTIME/"python312._pth").write_text("python312.zip\nDLLs\nLib/site-packages\n..\nimport site\n", encoding="ascii")

print("Bundling native modules...", flush=True)
native = []
needed = {"_asyncio", "_bz2", "_ctypes", "_decimal", "_elementtree", "_hashlib", "_lzma", "_multiprocessing", "_overlapped", "_queue", "_socket", "_sqlite3", "_ssl", "_uuid", "_wmi", "_zoneinfo", "pyexpat", "select", "unicodedata"}
for path in (PYTHON/"DLLs").glob("*.pyd"):
    if path.stem in needed:
        copy(path, RUNTIME/"DLLs"/path.name)
        native.append(path)
site = RUNTIME/"Lib"/"site-packages"
site.mkdir(parents=True, exist_ok=True)
qt = Path(importlib.util.find_spec("PyQt5").origin).parent
for filename in ["__init__.py", "QtCore.pyd", "QtGui.pyd", "QtWidgets.pyd", "QtTest.pyd"]:
    copy(qt/filename, site/"PyQt5"/filename)
    if filename.endswith(".pyd"):
        native.append(qt/filename)
for path in qt.glob("sip*.pyd"):
    copy(path, site/"PyQt5"/path.name)
    native.append(path)
for package in ["jwt", "cryptography", "certifi", "cffi", "pycparser"]:
    spec = importlib.util.find_spec(package)
    if spec and spec.origin:
        folder = Path(spec.origin).parent
        shutil.copytree(folder, site/package, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "tests"))
        native.extend(folder.rglob("*.pyd"))
for package in ["_cffi_backend", "typing_extensions"]:
    spec = importlib.util.find_spec(package)
    if spec and spec.origin:
        path = Path(spec.origin)
        copy(path, site/path.name)
        if path.suffix == ".pyd":
            native.append(path)
for group, names in {"platforms": ["qwindows.dll", "qoffscreen.dll"], "styles": ["qwindowsvistastyle.dll"], "imageformats": ["qico.dll", "qjpeg.dll", "qgif.dll"]}.items():
    for name in names:
        path = PYTHON/"Library"/"plugins"/group/name
        if path.exists():
            copy(path, RUNTIME/"Library"/"plugins"/group/name)
            native.append(path)

search_dirs = [PYTHON, PYTHON/"Library"/"bin", PYTHON/"DLLs"]
index = {}
for directory in search_dirs:
    for path in directory.glob("*.dll"):
        index.setdefault(path.name.lower(), path)
queue = native + [PYTHON/"python312.dll", PYTHON/"python.exe"]
seen = set()
missing = set()
while queue:
    current = queue.pop()
    if str(current).lower() in seen:
        continue
    seen.add(str(current).lower())
    for name in imports(current):
        dependency = index.get(name.lower())
        if dependency:
            if not (RUNTIME/dependency.name).exists():
                copy(dependency, RUNTIME/dependency.name)
            queue.append(dependency)
        elif not (Path(os.environ.get("WINDIR", "C:/Windows"))/"System32"/name).exists() and not name.lower().startswith(("api-ms-", "ext-ms-")):
            missing.add(name)
print("Native dependencies copied:", len(seen), "unresolved:", sorted(missing), flush=True)
if missing:
    raise RuntimeError("Resolve native dependencies before releasing: " + ", ".join(missing))

licenses = OUT/"licenses"
licenses.mkdir(exist_ok=True)
for name in ["PyQt5", "PyQt5-sip", "cryptography", "PyJWT", "certifi", "cffi", "pycparser"]:
    try:
        distribution = metadata.distribution(name)
        target = licenses/name
        target.mkdir(exist_ok=True)
        meta = distribution.read_text("METADATA")
        (target/"METADATA.txt").write_text(meta or "", encoding="utf-8")
        for entry in distribution.files or []:
            if "license" in str(entry).lower() or "copying" in str(entry).lower() or "notice" in str(entry).lower():
                path = Path(distribution.locate_file(entry))
                if path.is_file():
                    copy(path, target/path.name)
    except metadata.PackageNotFoundError:
        pass
license_python = PYTHON/"LICENSE_PYTHON.txt"
if license_python.exists():
    copy(license_python, licenses/"LICENSE_PYTHON.txt")
for filename in ["COPYING", "COPYING.LESSER", "LICENSE"]:
    candidates = [PYTHON/"Library"/"doc"/"qt"/filename, PYTHON/"Library"/"share"/"licenses"/"qt"/filename]
    for path in candidates:
        if path.exists():
            copy(path, licenses/("Qt-"+filename))

compiler = Path(os.environ.get("WINDIR", "C:/Windows"))/"Microsoft.NET"/"Framework64"/"v4.0.30319"/"csc.exe"
if compiler.exists():
    result = subprocess.run([str(compiler), "/nologo", "/target:winexe", "/reference:System.Windows.Forms.dll", "/optimize+", "/out:"+str(OUT/"AskPaw.exe"), str(BASE/"Launcher.cs")], capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stdout+result.stderr)
else:
    print("C# launcher unavailable; Start.cmd remains available.")

print("Portable directory:", OUT, flush=True)
