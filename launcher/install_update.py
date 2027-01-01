"""Windows standalone updates, following Crackdown's verified full-package path."""
import argparse
from contextlib import contextmanager
import ctypes
import hashlib
from hashlib import sha256
from ssl import SSLCertVerificationError
from urllib.parse import urlsplit
from http.client import HTTPSConnection, HTTPException
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
import zlib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from check_updates import (AGENT, GITHUB, IDENTITY_REPO, LIMIT, check_limit, latest_release,
                           package_names, release_info, version, PACKAGE, asset_commit)

PAYLOAD = "support/payload/"
IDENTITY = PAYLOAD + "release.json"
SUMS = "support/SHA256SUMS"
PREPARE = "support/.prepare-required"
READY = "assets/installed/.bodycount-ready-v1.json"
LAUNCHER = "Bodycount Launcher.exe"
HOST = "game/Bodycount.exe"
REQUIRED = {LAUNCHER, HOST, "bodycount.exe", "recomplauncher.json", "assets/SETUP.txt", IDENTITY,
            *(PAYLOAD + name for name in ("python/python.exe", "python/python312._pth", "setup_backend.py",
                                          "check_updates.py", "install_update.py", "portable_build.py", "files.sha256"))}
SEEDS = {"assets/pc/" + name for name in ("d3d12/shaders.bin", "d3d12/pipelines.bin",
                                          "d3d12/shader-preparation.json", "shaders_dxbc.bin", "shaders_spirv.bin")}


class RollbackError(RuntimeError):
    """Retain the staged backups until the user has recovered changed files."""


def require(condition, message="Invalid Bodycount release. Check for updates again."):
    if not condition:
        raise ValueError(message)


def progress(percent, text):
    print(f"PROGRESS {percent} {text}", flush=True)


def owned(name):
    if not name.isascii() or any(not part or part.endswith((" ", ".")) or PureWindowsPath(part).is_reserved()
                                 or re.search(r'[\\:*?"<>|~\x00-\x1f\x7f]', part) for part in name.split("/")):
        return False
    return (name in REQUIRED or name in SEEDS or name == "support/Read me.md"
            or name.startswith((PAYLOAD, "support/licenses/", "game/compiler/config/", "game/compiler/include/",
                                "game/compiler/xdk/"))
            or bool(re.fullmatch(r"game/compiler/(Bodycount\.lib|LLVM-LICENSE\.txt|clang\.exe|"
                                 r"lld-link\.exe|xex_recomp\.exe)", name))
            or bool(re.fullmatch(r"game/(compiler/)?(avcodec-\d+|avutil-\d+|swresample-\d+|dxcompiler|dxil|"
                                 r"msvcp\d+(_atomic_wait)?|vcruntime\d+(_1)?)\.dll", name)))


def local(root, name):
    path = root / name
    require(path.resolve() == path and not path.is_symlink() and not path.is_junction(),
            f"Refusing redirected file {name}.")
    return path


def digest(path):
    if not path.exists():
        return None
    require(path.is_file(), f"Expected a file at {path}.")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inventory(root):
    with local(root, SUMS).open("rb") as stream:
        data = stream.read(LIMIT + 1)
    require(len(data) <= LIMIT)
    files, seen = {}, set()
    for line in data.decode("utf-8").splitlines():
        value, _, name = line.partition("  ")
        require(owned(name) and name.casefold() not in seen and re.fullmatch("[0-9a-f]{64}", value),
                "Unexpected or duplicate path in the release inventory.")
        seen.add(name.casefold())
        files[name] = value
    require(REQUIRED <= files.keys(), "Incomplete Windows package.")
    require(digest(local(root, IDENTITY)) == files[IDENTITY], "The release settings have changed.")
    return files, sha256(data).hexdigest()


@contextmanager
def open_download(url, tag, name):
    github = url == f"https://github.com/{GITHUB}/releases/download/{tag}/{name}"
    if not github:
        require(asset_commit(url, tag), "Unexpected update location.")
    service = "api.github.com" if github else "gitlab.com"
    check_limit(service)
    for attempt in range(2):
        parts = urlsplit(url)
        client = HTTPSConnection(parts.netloc, timeout=25)
        try:
            path = parts.path + ("?" + parts.query if parts.query else "")
            client.request("GET", path, headers={"User-Agent": AGENT, "Accept-Encoding": "identity"})
            response = client.getresponse()
            if github and not attempt and response.status in (302, 307):
                url = response.getheader("Location") or ""
                dest = urlsplit(url)
                require(dest.scheme == "https" and dest.netloc in ("release-assets.githubusercontent.com",
                                                                   "objects.githubusercontent.com")
                        and dest.path.startswith("/") and not dest.fragment, "Unexpected release redirect.")
                continue
            if response.status in (403, 404, 408, 410, 429) or 500 <= response.status < 600:
                check_limit(service, response)
                raise HTTPException("Release download unavailable.")
            require(response.status == 200, "Unexpected release response.")
            yield response
            return
        finally:
            client.close()


@contextmanager
def staged_download(target):
    stream = target.open("xb")
    try:
        with stream:
            yield stream
    except BaseException:
        target.unlink(missing_ok=True)
        raise


def download(repo, tag, item, target):
    require(repo, "No release feed configured.")
    require(repo == IDENTITY_REPO and version(tag) and item.get("name") in package_names(tag))
    size = item["size"]
    urls = [item["url"]]
    if "mirror" in item:
        urls.append(item["mirror"])
    # Both URLs were matched to the same release, name, size and digest by latest_release.
    with staged_download(target) as stream:
        for index, url in enumerate(urls):
            received, value = 0, sha256()
            try:
                with open_download(url, tag, item["name"]) as response:
                    require(response.length in (None, size), "Unexpected release size.")
                    while received < size:
                        block = response.read(min(LIMIT, size - received))
                        if not block:
                            raise HTTPException("Incomplete release download.")
                        value.update(block)
                        try:
                            stream.write(block)
                        except OSError as error:
                            raise RuntimeError("Could not save the update.") from error
                        received += len(block)
                        progress(5 + 65 * received // size, "Downloading update")
                    require(not response.read(1) and item["digest"] == "sha256:" + value.hexdigest(),
                            "The release download failed SHA-256 verification.")
                    return
            except SSLCertVerificationError:
                raise
            except (OSError, HTTPException) as error:
                if index + 1 == len(urls):
                    raise ValueError("Release download unavailable. Check again.") from error
                stream.seek(0)
                stream.truncate()
                progress(5, "Retrying from the verified mirror")


def extract(archive, new):
    prefix = PACKAGE.removesuffix(".zip") + "/"
    files, seen, total = {}, set(), 0
    with zipfile.ZipFile(archive) as package:
        require(len(package.infolist()) <= 4096)
        for entry in package.infolist():
            name = entry.filename.removeprefix(prefix)
            total += entry.file_size
            require(entry.orig_filename == prefix + name == entry.filename
                    and (name == SUMS or owned(name)) and name.casefold() not in seen
                    and not entry.external_attr & 0x400 and not entry.flag_bits & 1
                    and stat.S_IFMT(entry.external_attr >> 16) in (0, stat.S_IFREG)
                    and entry.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                    and 0 <= entry.file_size <= 512 << 20 and total <= 2 << 30,
                    "Unexpected, duplicate or protected file in the update.")
            seen.add(name.casefold())
            target = local(new, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            with package.open(entry) as source, target.open("xb") as stream:
                shutil.copyfileobj(source, stream, LIMIT)
            require(target.stat().st_size == entry.file_size)
            if name != SUMS:
                files[name] = digest(target)
    expected, _ = inventory(new)
    require(expected == files, "Release files do not match the package checksums.")


def plan(root, new):
    old, before = inventory(root)
    files, after = inventory(new)
    changes = {}
    old_names = {n.casefold(): n for n in old}
    for name, wanted in files.items():
        require(old_names.get(name.casefold(), name) == name, "Conflicting case in release files.")
        current = digest(local(root, name))
        if current != wanted:
            require(current is None or current == old.get(name), f"Preserving local edits to {name}. Move it aside first.")
            changes[name] = (current, wanted)
    for name in sorted(old.keys() - files.keys()):
        if digest(local(root, name)) == old[name]:
            changes[name] = (old[name], None)
    # The runtime and manager must both see that generated game code needs rechecking.
    if any(n == HOST or n.startswith(("game/compiler/", PAYLOAD + "tools/")) or
           n in (PAYLOAD + "portable_build.py", PAYLOAD + "files.sha256") for n in changes):
        if not local(root, PREPARE).exists():
            flag = new / PREPARE
            flag.write_bytes(b"Choose Prepare game to finish the update.\n")
            changes[PREPARE] = (None, digest(flag))
        marker = digest(local(root, READY))
        if marker is not None:
            changes[READY] = (marker, None)
    if IDENTITY in changes:
        changes[IDENTITY] = changes.pop(IDENTITY)
    changes[SUMS] = (before, after)
    return changes


def commit(root, stage, changes):
    new = stage / "new"
    require(plan(root, new) == changes, "Installed files changed. Check for updates again.")
    journal = []
    try:
        for name, (before, after) in changes.items():
            target, source = local(root, name), local(new, name)
            require(digest(target) == before, f"Local file changed during update at {name}.")
            if after:
                require(digest(source) == after, f"Staged file changed at {name}.")
            backup = stage / "old" / name
            if before:
                backup.parent.mkdir(parents=True, exist_ok=True)
                if not after:
                    target.replace(backup)
                    journal.append((target, backup))
                    continue
                shutil.copy2(target, backup)
            target.parent.mkdir(parents=True, exist_ok=True)
            source.replace(target)
            journal.append((target, backup if before else None))
    except BaseException:
        failures = []
        for target, backup in reversed(journal):
            try:
                if backup:
                    backup.replace(target)
                else:
                    target.unlink(missing_ok=True)
            except OSError as error:
                failures.append(error)
        if failures:
            raise RollbackError(f"Restore backups from {stage / 'old'}. {failures[0]}")
        raise


@contextmanager
def exclusive(root):
    # Share the launcher's mutex so a launch can't race final installation or setup.
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.restype = ctypes.c_void_p
    gate = ctypes.c_void_p(kernel.CreateMutexW(None, False, r"Local\XEXRecomp.Bodycount.Launch"))
    if not gate:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        require(kernel.WaitForSingleObject(gate, 0) in (0, 128), "Another launch or setup is in progress.")
        try:
            # Windows denies write access to a mapped executable. Never terminate a running game.
            try:
                with local(root, HOST).open("r+b"):
                    pass
            except PermissionError:
                raise ValueError("Close Bodycount and check write access to the game folder.") from None
            yield
        finally:
            kernel.ReleaseMutex(gate)
    finally:
        kernel.CloseHandle(gate)


def wait_for_exit(pid):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = ctypes.c_void_p
    handle = ctypes.c_void_p(kernel.OpenProcess(0x00100000, False, pid))
    if not handle:
        if ctypes.get_last_error() == 87:
            return
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        require(kernel.WaitForSingleObject(handle, 60000) == 0, "Close the launcher and try again.")
    finally:
        kernel.CloseHandle(handle)


def handoff(root, stage, pid, changes):
    # If Python is being replaced, run the worker from a private copy of the old interpreter.
    python = Path(sys.executable)
    prefix = PAYLOAD + "python/"
    if any(n.startswith(prefix) for n in changes):
        for name, expected in inventory(root)[0].items():
            if name.startswith(prefix):
                src = local(root, name)
                require(digest(src) == expected, "Repair the bundled Python before updating.")
                dest = stage / "runner" / name.removeprefix(prefix)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dest)
        python = stage / "runner/python.exe"
    worker = subprocess.Popen([python, "-I", "-B", "-X", "utf8", Path(__file__).resolve(), "--finish"],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              cwd=root, creationflags=subprocess.CREATE_NO_WINDOW)
    with worker.stdout:
        with worker.stdin:
            worker.stdin.write(json.dumps([stage.name, pid, os.getpid(), changes]).encode())
        require(worker.stdout.readline().strip() == b"ready", "Could not start the update helper.")


def finish(root):
    name, pid, helper, changes = json.load(sys.stdin)
    require(re.fullmatch(r"\.bodycount-update-[a-z0-9_]{8}", name))
    stage = local(root, name)
    keep = closed = False
    print("ready", flush=True)
    try:
        wait_for_exit(helper)
        wait_for_exit(pid)
        closed = True
        with exclusive(root):
            commit(root, stage, {n: tuple(pair) for n, pair in changes.items()})
    except Exception as error:
        keep = isinstance(error, RollbackError)
        ctypes.windll.user32.MessageBoxW(None, str(error), "Bodycount update failed", 0x10)
    finally:
        if not keep:
            if (stage / "runner").is_dir():
                # Release the copied interpreter's file handles before removing this job.
                subprocess.Popen([root / PAYLOAD / "python/python.exe", "-I", "-B", "-c",
                                  "import shutil,sys,time; time.sleep(2); shutil.rmtree(sys.argv[1])", stage],
                                 cwd=root, creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                shutil.rmtree(stage, ignore_errors=True)
    if closed and not keep:
        subprocess.Popen([root / LAUNCHER], cwd=root)


def install(root, tag, pid):
    require(os.environ.get("RECOMPLAUNCHER") != "1", "RecompLauncher manages updates.")
    progress(1, "Checking release")
    info = release_info(local(root, IDENTITY))
    require(info, "No release feed has been configured.")
    repo, _, installed = info
    require(version(tag) and version(tag) > installed and pid > 0)
    inventory(root)
    release = latest_release(repo, installed)
    require(release and release["tag_name"] == tag, "The available version changed. Check again.")
    item = release["item"]
    require(item, "No verified Windows release is available.")
    stage = Path(tempfile.mkdtemp(prefix=".bodycount-update-", dir=root))
    try:
        download(repo, tag, item, stage / PACKAGE)
        progress(75, "Verifying release files")
        new = stage / "new"
        extract(stage / PACKAGE, new)
        target = release_info(new / IDENTITY)
        require(target and target[0] == repo and target[2] == version(tag), "Wrong game or version in update.")
        progress(90, "Checking installed files")
        with exclusive(root):
            changes = plan(root, new)
        progress(98, "Restarting launcher")
        handoff(root, stage, pid, changes)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    print("restart", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--install", metavar="TAG")
    actions.add_argument("--finish", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--wait-pid", type=int, default=0)
    args = parser.parse_args()
    require(os.environ.get("RECOMPLAUNCHER") != "1", "RecompLauncher manages updates for this installation.")
    require(HERE.name == "payload" and HERE.parent.name == "support", "Use the standalone Windows launcher.")
    root = HERE.parents[1]
    if args.finish:
        finish(root)
    else:
        install(root, args.install, args.wait_pid)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except (OSError, ValueError, RuntimeError, HTTPException, EOFError, zipfile.BadZipFile, zlib.error) as error:
        sys.exit(str(error) or "Could not verify this update. Check the installation and try again.")

