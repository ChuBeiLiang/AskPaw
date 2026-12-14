from pathlib import Path
import hashlib, json, shutil, zipfile
base = Path(__file__).resolve().parent
old = base/"release"/"AskPaw-0.1.0-Windows"
release = base/"release"/"AskPaw-0.2.0-Windows"
release.mkdir(parents=True, exist_ok=True)
for name in ["runtime", "licenses"]:
    if not (release/name).exists():
        shutil.copytree(old/name, release/name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
shutil.copy2(old/"AskPaw.exe", release/"AskPaw.exe")
for name in ["main.py", "LICENSE", "THIRD_PARTY.md", "requirements.txt", "build_portable.py", "Launcher.cs", "Start.cmd", "release_v02.py"]:
    shutil.copy2(base/name, release/name)
for name in ["README.md", "DEPLOY.md", "TEST_REPORT.md"]:
    shutil.copy2(base/"docs_v02"/name, release/name)
for package in ["askpaw", "tests"]:
    for source in (base/package).rglob("*.py"):
        target = release/source.relative_to(base)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source,target)
for source in (base/"qa-v02").glob("*.png"):
    target = release/"preview"/source.name
    target.parent.mkdir(exist_ok=True)
    shutil.copy2(source,target)
destination = Path("C:/Users/lwh/AppData/Local/Temp/AskPaw-0.2.0-Windows.zip")
with zipfile.ZipFile(destination,"w",zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
    for source in release.rglob("*"):
        if not source.is_file(): continue
        relative = source.relative_to(release)
        if any(p in {"__pycache__","data","qa-temp"} for p in relative.parts) or source.suffix in {".pyc",".bin"}: continue
        archive.write(source,"AskPaw-0.2.0-Windows/"+relative.as_posix())
with zipfile.ZipFile(destination) as archive:
    assert archive.testzip() is None
    assert "AskPaw-0.2.0-Windows/askpaw/ui_v2.py" in archive.namelist()
    assert not any("account.bin" in n or "/data/" in n for n in archive.namelist())
print(json.dumps({"file":str(destination),"size_mb":round(destination.stat().st_size/1024**2,2),"sha256":hashlib.sha256(destination.read_bytes()).hexdigest()}))
