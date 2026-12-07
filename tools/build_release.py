"""Build the release files into dist/:

  dist/disneyuniverse.apworld            - the APWorld (install it in Archipelago)
  dist/DisneyUniverseAP-<version>.zip    - the mod, with a bundled Python (no install needed)

Used by .github/workflows/release.yml; also runs locally on Windows:
    python tools/build_release.py [version]
The version defaults to world_version in apworld/disneyuniverse/archipelago.json.
"""
import json
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")
CACHE = os.path.join(DIST, "_cache")
APWORLD_SRC = os.path.join(ROOT, "apworld", "disneyuniverse")

# embeddable CPython bundled in the mod zip (64-bit, same as the dev setup)
PY_VERSION = "3.13.9"
PY_TAG = "313"
PY_URL = f"https://www.python.org/ftp/python/{PY_VERSION}/python-{PY_VERSION}-embed-amd64.zip"

# files/folders of the repo that go into the mod zip
MOD_FILES = [
    "client/builds.py", "client/dudbg.py", "client/events.py", "client/overlay.py",
    "ap/bridge.py", "ap/yamls/example.yaml",
    # location/item tables read by the bridge and the mod (same path as in the repo)
    "apworld/disneyuniverse/data/locations.json", "apworld/disneyuniverse/data/items.json",
    "runs/fullscreen_all_logs.bat", "runs/fullscreen_archipelago_logs.bat",
    "runs/windowed_all_logs.bat", "runs/windowed_archipelago_logs.bat",
    "runs/server.example.txt",
    "reset_save.bat", "README.md", "README.pt.md", "LICENSE", "requirements.txt",
]


def world_version() -> str:
    with open(os.path.join(APWORLD_SRC, "archipelago.json"), encoding="utf-8") as f:
        return json.load(f)["world_version"]


def zip_dir(src: str, dest: str, arc_root: str) -> None:
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for base, dirs, files in os.walk(src):
            dirs[:] = sorted(d for d in dirs if d != "__pycache__")
            for name in sorted(files):
                if name.endswith((".pyc", ".pyo")):
                    continue
                full = os.path.join(base, name)
                rel = os.path.relpath(full, src).replace(os.sep, "/")
                z.write(full, f"{arc_root}/{rel}" if arc_root else rel)


def build_apworld() -> str:
    dest = os.path.join(DIST, "disneyuniverse.apworld")
    zip_dir(APWORLD_SRC, dest, "disneyuniverse")
    return dest


def fetch_python() -> str:
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, os.path.basename(PY_URL))
    if not os.path.exists(path):
        print(f"downloading {PY_URL}")
        with urllib.request.urlopen(PY_URL) as r, open(path + ".part", "wb") as f:
            shutil.copyfileobj(r, f)
        os.replace(path + ".part", path)
    return path


def build_mod(version: str) -> str:
    name = f"DisneyUniverseAP-{version}"
    stage = os.path.join(DIST, name)
    shutil.rmtree(stage, ignore_errors=True)
    for rel in MOD_FILES:
        dst = os.path.join(stage, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(os.path.join(ROOT, rel), dst)
    os.makedirs(os.path.join(stage, "data"))
    open(os.path.join(stage, "data", ".gitkeep"), "w").close()

    # bundled Python: embeddable zip + the requirements installed next to it
    py_dir = os.path.join(stage, "python")
    with zipfile.ZipFile(fetch_python()) as z:
        z.extractall(py_dir)
    site = os.path.join(py_dir, "Lib", "site-packages")
    subprocess.check_call([
        sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-compile",
        "-r", os.path.join(ROOT, "requirements.txt"), "--target", site,
        "--only-binary=:all:", "--platform", "win_amd64",
        "--python-version", PY_VERSION.rsplit(".", 1)[0], "--implementation", "cp",
    ])
    # the embeddable Python ignores PYTHONPATH and only searches what its ._pth file lists
    with open(os.path.join(py_dir, f"python{PY_TAG}._pth"), "w", encoding="ascii") as f:
        f.write(f"python{PY_TAG}.zip\n.\nLib\\site-packages\n")

    # smoke test: the bundled Python can load the mod and its dependencies
    if os.name == "nt":
        subprocess.check_call([
            os.path.join(py_dir, "python.exe"), "-I", "-c",
            "import sys, os; sys.path.insert(0, os.path.join(os.getcwd(), 'client'));"
            "import websockets, pefile, capstone, events, overlay; print('bundled python OK')",
        ], cwd=stage)
        shutil.rmtree(os.path.join(stage, "client", "__pycache__"), ignore_errors=True)
        for leftover in ("logs",):          # anything the import may have created
            shutil.rmtree(os.path.join(stage, leftover), ignore_errors=True)

    dest = os.path.join(DIST, name + ".zip")
    zip_dir(stage, dest, name)
    return dest


def main() -> None:
    version = (sys.argv[1] if len(sys.argv) > 1 else world_version()).lstrip("v")
    if version != world_version():
        sys.exit(f"version {version} != world_version {world_version()} in archipelago.json")
    os.makedirs(DIST, exist_ok=True)
    for path in (build_apworld(), build_mod(version)):
        print(f"built {os.path.relpath(path, ROOT)} ({os.path.getsize(path) // 1024} KB)")


if __name__ == "__main__":
    main()
