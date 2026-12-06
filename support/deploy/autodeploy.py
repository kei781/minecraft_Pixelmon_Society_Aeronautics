#!/usr/bin/python3
"""Root-owned deployment controller for the N100 PSA support service."""

import argparse
import contextlib
import fcntl
import grp
import hashlib
import http.client
import json
import os
from pathlib import Path
import pwd
import re
import stat
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request


INSTALL = Path("/opt/psa-support")
STATE = INSTALL / "autodeploy"
PYTHON = str(INSTALL / ".venv/bin/python")
UNIT = "psa-support.service"
CONTROL_DIR = Path("/etc/systemd/system")
DROP_IN_SOURCE = "psa-support.service.d/10-autodeploy.conf"
DROP_IN = str(CONTROL_DIR / DROP_IN_SOURCE)
INSTALLED_CONTROLS = {
    "autodeploy.py": Path("/usr/local/libexec/psa-support-autodeploy.py"),
    "psa-support-autodeploy.service": CONTROL_DIR / "psa-support-autodeploy.service",
    "psa-support-autodeploy.timer": CONTROL_DIR / "psa-support-autodeploy.timer",
    DROP_IN_SOURCE: Path(DROP_IN),
}
SYSTEMCTL = "/usr/bin/systemctl"
REPO = "/repos/kei781/minecraft_Pixelmon_Society_Aeronautics"
API = "https://api.github.com" + REPO
RAW = "https://raw.githubusercontent.com/kei781/minecraft_Pixelmon_Society_Aeronautics"
WORKFLOW = "python-tests.yml"
WORKFLOW_NAME = "Python regression tests"
WORKFLOW_BLOB = "bb7b67a2045a52e993384f8fc7edaeef3537a678"
# The installer pin matches the reviewed version restored on main at 98d2937.
# The development lock is not installed on N100, so its reviewed blob is pinned here.
OPERATOR_FILES = {
    "uv.lock": "bdb81387c76ba5a08a43973fbc084832ccb9be99",
    "deploy/install.sh": "f7b527134324e61277404f46b91e6e57dfef913e",
    "deploy/psa-support.service": "5967837af05498f6ac394361c15e59d691d77907",
}
SHA = re.compile(r"[0-9a-f]{40}")
DIGEST = re.compile(r"[0-9a-f]{64}")
MODULE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\.py")
READY = r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2},[0-9]{3} psa_support INFO Connected; exact channel allowlist active"
BOT_ARGS = ("--config", "/etc/psa-support.json", "run")
# Keep in sync with the drop-in. The child argv identifies the immutable release
# used by the current process even if the current symlink has since changed.
LAUNCH = ('import sys; from pathlib import Path; release = sys.argv.pop(1); '
          'sys.path[:] = [release] + [p for p in sys.path if p != "/opt/psa-support"]; '
          'import psa_support; Path(psa_support.__file__).parent == Path(release) / "psa_support" '
          'or sys.exit("Unexpected support package path"); from psa_support.cli import main; main()')
VALIDATE = """
import os
from pathlib import Path
import sys

release = Path(sys.argv[1])
package = release / "psa_support"
for source in package.glob("*.py"):
    compile(source.read_bytes(), str(source), "exec")
sys.path.insert(0, str(release))
import psa_support
from psa_support.bot import SupportBot
from psa_support.cli import main
os.execv(sys.executable, (sys.executable, "-I", "-B", "-c", sys.argv[2], str(release), "--help"))
"""
CLEAN_ENV = {"PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "LANG": "C"}
MAX_MODULES = 64
MAX_MODULE = 128 * 1024
MAX_SOURCE = 1024 * 1024
MAX_API = 2 * 1024 * 1024


class DeployError(Exception):
    pass


class LockBusy(DeployError):
    pass


class OperatorAction(DeployError):
    pass


class RateLimited(DeployError):
    def __init__(self, until):
        super().__init__("GitHub rate limit")
        self.until = until


def matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def require(condition, message):
    if not condition:
        raise DeployError(message)


def blob_id(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def source_digest(files):
    manifest = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
    return hashlib.sha256(json.dumps(manifest, sort_keys=True).encode("ascii")).hexdigest()


def check_modules(names):
    require(0 < len(names) <= MAX_MODULES and all(matches(MODULE, name) for name in names)
            and {"__init__.py", "bot.py", "cli.py"}.issubset(names),
            "unsupported support package layout")


class NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class GitHub:
    def __init__(self):
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirects())

    def fetch(self, url, limit, json_api=False):
        headers = {"User-Agent": "psa-support-autodeploy"}
        if json_api:
            headers.update({"Accept": "application/vnd.github+json",
                            "Cache-Control": "no-cache",
                            "X-GitHub-Api-Version": "2022-11-28"})
        try:
            with self.opener.open(urllib.request.Request(url, headers=headers), timeout=12) as response:
                data = response.read(limit + 1)
        except urllib.error.HTTPError as error:
            with error:
                if json_api and (error.code == 429 or (
                        error.code == 403 and (error.headers.get("X-RateLimit-Remaining") == "0"
                                               or error.headers.get("Retry-After")))):
                    now = int(time.time())
                    retry = error.headers.get("Retry-After", "")
                    reset = error.headers.get("X-RateLimit-Reset", "")
                    until = now + int(retry) if retry.isdecimal() else (
                        int(reset) if reset.isdecimal() else now + 300)
                    raise RateLimited(max(now + 60, min(until, now + 86400))) from None
            raise DeployError(f"GitHub HTTP {error.code}") from None
        except (OSError, http.client.HTTPException):
            raise DeployError("GitHub request failed") from None
        require(len(data) <= limit, "GitHub response exceeded size limit")
        return data

    def api(self, path):
        data = json.loads(self.fetch(API + path, MAX_API, json_api=True))
        require(isinstance(data, dict), "invalid GitHub response")
        return data

    def head(self):
        ref = self.api("/git/ref/heads/main")
        obj = ref["object"]
        require(ref.get("ref") == "refs/heads/main" and obj.get("type") == "commit"
                and matches(SHA, obj.get("sha")), "invalid main ref")
        return obj["sha"]

    def check_forward(self, previous, head):
        comparison = self.api(f"/compare/{previous}...{head}?per_page=1")
        require(comparison.get("status") == "ahead" and comparison.get("behind_by") == 0
                and comparison["base_commit"]["sha"] == previous
                and comparison["merge_base_commit"]["sha"] == previous,
                "main no longer descends from the applied revision")

    def ci_status(self, head):
        query = urllib.parse.urlencode(
            {"branch": "main", "event": "push", "head_sha": head, "per_page": "1"})
        runs = self.api(f"/actions/workflows/{WORKFLOW}/runs?{query}")["workflow_runs"]
        require(isinstance(runs, list) and len(runs) <= 1, "invalid workflow response")
        if not runs:
            return "pending"
        run = runs[0]
        require(run.get("name") == WORKFLOW_NAME and run.get("path") == f".github/workflows/{WORKFLOW}"
                and run.get("head_branch") == "main" and run.get("head_sha") == head
                and run.get("event") == "push", "workflow run identity does not match main HEAD")
        if run.get("status") != "completed":
            return "pending"
        return "passed" if run.get("conclusion") == "success" else "ci_failed"

    def tree(self, sha):
        require(matches(SHA, sha), "invalid Git tree identifier")
        tree = self.api(f"/git/trees/{sha}")
        require(tree.get("sha") == sha and tree.get("truncated") is False
                and isinstance(tree.get("tree"), list), "incomplete Git tree")
        entries = {}
        for entry in tree["tree"]:
            name = entry["path"]
            require(isinstance(name, str) and name not in ("", ".", "..") and "/" not in name
                    and name not in entries, "invalid Git tree entry")
            entries[name] = entry
        return entries

    @staticmethod
    def entry(entries, name, kind):
        entry = entries.get(name, {})
        modes = {"tree": ("040000",), "blob": ("100644", "100755")}
        require(entry.get("type") == kind and entry.get("mode") in modes[kind]
                and matches(SHA, entry.get("sha")), "unsupported Git entry type or missing file")
        return entry

    def package(self, head, installed, controls, cached):
        commit = self.api(f"/git/commits/{head}")
        require(commit.get("sha") == head, "Git commit did not match main HEAD")
        root = self.tree(commit["tree"]["sha"])
        github = self.tree(self.entry(root, ".github", "tree")["sha"])
        workflows = self.tree(self.entry(github, "workflows", "tree")["sha"])
        if not self.same_blob(workflows, WORKFLOW, WORKFLOW_BLOB):
            raise OperatorAction(f".github/workflows/{WORKFLOW} changed and requires operator action")
        support = self.tree(self.entry(root, "support", "tree")["sha"])
        deploy = self.tree(self.entry(support, "deploy", "tree")["sha"])
        for name, data in installed.items():
            if not self.same_blob(support, name, blob_id(data)):
                raise OperatorAction(f"{name} changed and requires operator action")
        if {"setup.py", "setup.cfg", "MANIFEST.in"}.intersection(support):
            raise OperatorAction("package schema changed and requires operator action")
        for path, expected in OPERATOR_FILES.items():
            entries, name = (deploy, path.split("/")[1]) if "/" in path else (support, path)
            if not self.same_blob(entries, name, expected):
                raise OperatorAction(f"{path} changed and requires operator action")
        try:
            drop_in_tree = self.entry(deploy, UNIT + ".d", "tree")["sha"]
        except DeployError:
            raise OperatorAction(f"{DROP_IN_SOURCE} changed and requires operator action") from None
        drop_ins = self.tree(drop_in_tree)
        if set(drop_ins) != {DROP_IN_SOURCE.rsplit("/", 1)[-1]}:
            raise OperatorAction(f"{UNIT}.d entries changed and require operator action")
        for path, data in controls.items():
            entries = drop_ins if path == DROP_IN_SOURCE else deploy
            if not self.same_blob(entries, path.rsplit("/", 1)[-1], blob_id(data)):
                raise OperatorAction(f"{path} differs from the installed control and requires operator action")

        modules = self.tree(self.entry(support, "psa_support", "tree")["sha"])
        check_modules(modules)
        expected_size = 0
        for name in modules:
            size = self.entry(modules, name, "blob").get("size")
            require(type(size) is int and 0 <= size <= MAX_MODULE, "invalid support module size")
            expected_size += size
        require(expected_size <= MAX_SOURCE, "support package exceeded size limit")
        blobs = {blob_id(data): data for data in cached.values()}
        files = {}
        for name, entry in modules.items():
            data = blobs.get(entry["sha"])
            if data is None:
                data = self.fetch(f"{RAW}/{head}/support/psa_support/{name}", entry["size"])
            require(len(data) == entry["size"] and blob_id(data) == entry["sha"],
                    "module contents did not match the verified Git commit")
            files[name] = data
        return files

    @classmethod
    def same_blob(cls, entries, name, expected):
        try:
            return cls.entry(entries, name, "blob")["sha"] == expected
        except DeployError:
            return False


def trusted(path, info, kind):
    require(kind(info.st_mode) and info.st_uid == 0
            and (kind is stat.S_ISLNK or not info.st_mode & 0o022),
            f"unsafe local {path.name}")


def directory(path):
    trusted(path, path.lstat(), stat.S_ISDIR)


def regular(path, limit):
    trusted(path, path.lstat(), stat.S_ISREG)
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        trusted(path, info, stat.S_ISREG)
        require(info.st_size <= limit, "local file exceeded size limit")
        data = stream.read(limit + 1)
        updated = os.fstat(stream.fileno())
        require(info.st_ctime_ns == updated.st_ctime_ns and len(data) == info.st_size,
                "local file changed while reading")
        return data, updated.st_ctime_ns


def installed_control_files():
    controls = {}
    for name, path in INSTALLED_CONTROLS.items():
        try:
            directory(path.parent)
            controls[name] = regular(path, MAX_MODULE)[0]
        except (DeployError, OSError):
            raise OperatorAction(f"{name} installed control is missing or unsafe") from None
    return controls


def read_package(package, installed=False):
    directory(package)
    directory_ctime = package.stat().st_ctime_ns
    changed = directory_ctime
    names = set(os.listdir(package))
    if installed:
        if "__pycache__" in names:
            directory(package / "__pycache__")
            names.remove("__pycache__")
        # Legacy Mac archives may have metadata alongside the actual modules.
        for name in tuple(names):
            if name.startswith("._"):
                module = name[2:]
                require(matches(MODULE, module) and module in names, "unmatched AppleDouble sidecar")
                sidecar = package / name
                trusted(sidecar, sidecar.lstat(), stat.S_ISREG)
                names.remove(name)
    check_modules(names)
    files = {}
    remaining = MAX_SOURCE
    for name in sorted(names):
        data, ctime = regular(package / name, min(MAX_MODULE, remaining))
        remaining -= len(data)
        changed = max(changed, ctime)
        files[name] = data
    require(package.stat().st_ctime_ns == directory_ctime, "local package changed while reading")
    return files, changed


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_file(path, data, mode):
    with path.open("xb") as stream:
        os.fchmod(stream.fileno(), mode)
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


class Storage:
    def __init__(self, root):
        self.root = root
        self.releases = root / "releases"
        self.state_file = root / "state.json"
        self.current = root / "current"

    @contextlib.contextmanager
    def lock(self, bootstrap=False, *, shared=False):
        for path in (self.root, self.releases):
            if bootstrap:
                path.mkdir(exist_ok=True, mode=0o755)
            directory(path)
            if bootstrap:
                sync_dir(path.parent)
        path = self.root / "lock"
        flags = os.O_RDONLY if shared else os.O_CREAT | os.O_RDWR
        fd = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        try:
            info = os.fstat(fd)
            trusted(path, info, stat.S_ISREG)
            mode = fcntl.LOCK_SH if shared else fcntl.LOCK_EX
            try:
                fcntl.flock(fd, mode | fcntl.LOCK_NB)
            except BlockingIOError:
                raise LockBusy("support operation or deployment holds the lock") from None
            if not shared:
                gid = grp.getgrnam("psa-support").gr_gid
                if info.st_gid != gid:
                    os.fchown(fd, -1, gid)
                if stat.S_IMODE(info.st_mode) != 0o640:
                    os.fchmod(fd, 0o640)
            yield fd
        finally:
            os.close(fd)

    def load(self):
        try:
            state = json.loads(regular(self.state_file, 16384)[0])
        except FileNotFoundError:
            return None
        require(state["version"] == 1 and matches(DIGEST, state["release"])
                and matches(DIGEST, state["baseline"])
                and (state["applied"] is None or matches(SHA, state["applied"])),
                "invalid deployment state")
        pending = state["pending"]
        if pending:
            require(matches(SHA, pending["sha"]) and matches(DIGEST, pending["release"])
                    and pending["release"] != state["release"], "invalid pending deployment")
        return state

    def record(self, state, status, **updates):
        new = dict(state, status=status, **updates)
        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
            path = Path(tmp) / "state"
            write_file(path, (json.dumps(new, sort_keys=True) + "\n").encode("ascii"), 0o600)
            os.replace(path, self.state_file)
            sync_dir(self.root)
        state.update(new)
        print(f"{status}: {state.get('detail', '')}", flush=True)

    def pointer(self):
        try:
            trusted(self.current, self.current.lstat(), stat.S_ISLNK)
            target = os.readlink(self.current)
        except FileNotFoundError:
            return None
        digest = target.removeprefix("releases/")
        require(target == f"releases/{digest}" and matches(DIGEST, digest), "unsafe release pointer")
        return digest

    def files(self, digest):
        require(matches(DIGEST, digest), "invalid release digest")
        release = self.releases / digest
        directory(release)
        require(os.listdir(release) == ["psa_support"], "unsupported release layout")
        files, _ = read_package(release / "psa_support")
        require(source_digest(files) == digest, "immutable release digest mismatch")
        return files

    def point(self, digest):
        self.files(digest)
        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
            link = Path(tmp) / "current"
            link.symlink_to(f"releases/{digest}")
            os.replace(link, self.current)
            sync_dir(self.root)

    def stage(self, files):
        check_modules(files)
        digest = source_digest(files)
        release = self.releases / digest
        if not os.path.lexists(release):
            with tempfile.TemporaryDirectory(dir=self.releases) as tmp:
                staged = Path(tmp) / "release"
                staged.mkdir(mode=0o755)
                package = staged / "psa_support"
                package.mkdir(mode=0o755)
                for name, data in files.items():
                    write_file(package / name, data, 0o444)
                package.chmod(0o555)
                sync_dir(package)
                staged.rename(release)
                release.chmod(0o555)
                sync_dir(release)
                sync_dir(self.releases)
        self.files(digest)
        return digest


def command(argv, timeout=10, output=True):
    try:
        return subprocess.run(argv, check=False, env=CLEAN_ENV, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE if output else subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        raise DeployError(f"{Path(argv[0]).name} could not complete") from None


class Runtime:
    def validate(self, release):
        # Hide the installed package, config, bot data and auth, local sockets,
        # and other processes owned by the same UID. Bind only the venv and candidate.
        argv = ["/usr/bin/systemd-run", "--quiet", "--wait", "--collect", "--service-type=exec"]
        for setting in (
            "User=psa-support", "Group=psa-support", "WorkingDirectory=/",
            "NoNewPrivileges=yes", "CapabilityBoundingSet=", "ProtectSystem=strict",
            "ProtectHome=yes", "PrivateDevices=yes", "PrivateTmp=yes", "PrivateNetwork=yes",
            "SystemCallFilter=~@network-io", "RuntimeMaxSec=25s", "TimeoutStopSec=5s",
            "StandardOutput=null", "StandardError=null",
            "TemporaryFileSystem=/opt:ro /var:ro /run:ro /proc:ro",
            "InaccessiblePaths=-/etc/psa-support.json -/etc/psa-support.env",
            f"BindReadOnlyPaths={INSTALL / '.venv'} {release}",
        ):
            argv.append("--property=" + setting)
        argv.extend(["/usr/bin/env", "-i", "PATH=/usr/bin:/bin", "HOME=/nonexistent", "LANG=C",
                     PYTHON, "-I", "-B", "-c", VALIDATE, str(release), LAUNCH])
        require(command(argv, timeout=40, output=False).returncode == 0, "isolated launcher validation failed")

    def properties(self, *names):
        result = command([SYSTEMCTL, "show", UNIT, *("--property=" + n for n in names)])
        require(result.returncode == 0, "could not inspect the support unit")
        return dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)

    def check_drop_in(self):
        info = self.properties("DropInPaths", "NeedDaemonReload")
        require(DROP_IN in info.get("DropInPaths", "").split() and info.get("NeedDaemonReload") == "no",
                "reviewed support drop-in must be installed and daemon-reloaded")

    def instance(self):
        info = self.properties("ActiveState", "SubState", "InvocationID", "MainPID")
        invocation, pid = info.get("InvocationID", ""), info.get("MainPID", "")
        if (info.get("ActiveState") == "active" and info.get("SubState") == "running"
                and re.fullmatch("[0-9a-f]{32}", invocation) and invocation != "0" * 32
                and re.fullmatch("[1-9][0-9]*", pid)):
            return invocation, pid
        return None

    def legacy_matches(self, digest):
        result = command(["/usr/bin/busctl", "get-property", "org.freedesktop.systemd1",
                          "/org/freedesktop/systemd1/unit/psa_2dsupport_2eservice",
                          "org.freedesktop.systemd1.Service", "ExecMainStartTimestamp"])
        stamp = re.fullmatch(r"t ([1-9][0-9]*)\n?", result.stdout)
        if result.returncode or not stamp:
            return False
        files, ctime = read_package(INSTALL / "psa_support", installed=True)
        return ctime <= int(stamp[1]) * 1000 and source_digest(files) == digest

    def matches_release(self, instance, digest, legacy=False):
        _, pid = instance
        try:
            with (Path("/proc") / pid / "cmdline").open("rb") as proc:
                argv = tuple(os.fsdecode(arg) for arg in proc.read(4097).rstrip(b"\0").split(b"\0"))
        except (FileNotFoundError, ProcessLookupError):
            return False
        managed = (PYTHON, "-I", "-B", "-c", LAUNCH, str(STATE / "releases" / digest), *BOT_ARGS)
        original = (PYTHON, str(INSTALL / ".venv/bin/psa-support"), *BOT_ARGS)
        return argv == managed or (legacy and argv == original and self.legacy_matches(digest))

    def ready(self, digest, legacy=False, previous=None):
        instance = self.instance()
        if (not instance or (previous and instance[0] == previous[0])
                or not self.matches_release(instance, digest, legacy=legacy)):
            return None
        invocation, pid = instance
        result = command(["/usr/bin/journalctl", "--quiet", "--no-pager", "--output=cat", "--lines=1",
                          "--grep=" + "^" + READY + "$", "_SYSTEMD_UNIT=" + UNIT,
                          "_SYSTEMD_INVOCATION_ID=" + invocation, "_PID=" + pid])
        if (result.returncode == 0 and re.fullmatch(READY, result.stdout.rstrip("\n"))
                and self.instance() == instance):
            return instance
        return None

    def restart(self, digest, previous):
        require(command([SYSTEMCTL, "restart", UNIT], timeout=105, output=False).returncode == 0,
                "support service restart failed")
        deadline = time.monotonic() + 75
        active = None
        while time.monotonic() < deadline:
            if active:
                require(self.instance() == active, "support invocation exited during observation")
                if time.monotonic() - ready_at >= 12:
                    return
            else:
                active = self.ready(digest, previous=previous)
                if active:
                    ready_at = time.monotonic()
            time.sleep(1)
        raise DeployError("support readiness or observation timed out")


class Deployment:
    def __init__(self, storage, github, runtime):
        self.storage, self.github, self.runtime = storage, github, runtime

    def bootstrap(self, state):
        if state is not None:
            print("Bootstrap already initialized", flush=True)
            return
        files, _ = read_package(INSTALL / "psa_support", installed=True)
        digest = self.storage.stage(files)
        require(self.storage.pointer() in (None, digest), "bootstrap pointer does not match installed files")
        self.storage.point(digest)
        self.storage.record(
            {"version": 1, "baseline": digest, "release": digest, "applied": None,
             "pending": None, "failed": None, "retry_after": 0},
            "baseline", detail="installed source preserved without assigning a Git revision")

    def recover(self, state, retry, reason="interrupted activation"):
        old = state["release"]
        failed = state["pending"]["sha"]
        require(self.storage.pointer() in (old, state["pending"]["release"]), "unexpected pending release pointer")
        try:
            if self.storage.pointer() != old:
                self.storage.point(old)
            if not self.runtime.ready(old, legacy=(old == state["baseline"])):
                if state["status"] == "rollback_failed" and not retry:
                    print("rollback_failed: waiting for operator retry or restored service", flush=True)
                    return 1
                self.runtime.check_drop_in()
                self.runtime.restart(old, self.runtime.instance())
        except (DeployError, OSError):
            self.storage.record(state, "rollback_failed", failed=failed,
                                detail=f"{failed}: previous release could not be confirmed healthy")
            return 1
        self.storage.record(state, "failed", pending=None, failed=failed,
                            failure_reason=reason, detail=f"{failed}: {reason}. Previous release is healthy")
        return 1

    def run(self, state, retry):
        require(state is not None, "run bootstrap before starting the deploy timer")
        if state["pending"]:
            return self.recover(state, retry)
        old = state["release"]
        require(self.storage.pointer() == old, "release pointer does not match deployment state")
        current = self.storage.files(old)
        self.runtime.check_drop_in()
        recorded = self.storage.record
        if time.time() < state["retry_after"]:
            print("pending: GitHub rate-limit cooldown", flush=True)
            return 0
        head = None
        try:
            head = self.github.head()
            if head == state["applied"]:
                healthy = self.runtime.ready(old, legacy=(old == state["baseline"]))
                recorded(state, "noop" if healthy else "degraded", head=head,
                         detail=f"{head}: already applied" if healthy else f"{head}: support readiness missing")
                return 0 if healthy else 1
            if head == state["failed"] and not retry:
                reason = state.get("failure_reason", "activation failed")
                recorded(state, "failed", head=head, detail=f"{head}: {reason}. Explicit retry required")
                return 1
            ci = self.github.ci_status(head)
            if ci == "ci_failed":
                recorded(state, "ci_failed", head=head, detail=f"{head}: main push workflow completed without success")
                return 0
            if ci != "passed":
                recorded(state, "pending", head=head, detail=f"{head}: waiting for successful main push CI")
                return 0
            if state["applied"]:
                self.github.check_forward(state["applied"], head)
            installed = {name: regular(INSTALL / name, MAX_MODULE)[0]
                         for name in ("requirements.lock", "pyproject.toml")}
            try:
                files = self.github.package(head, installed, installed_control_files(), current)
            except OperatorAction as error:
                recorded(state, "operator_required", head=head, failed=head,
                         failure_reason=str(error), detail=f"{head}: {error}")
                return 1
            digest = self.storage.stage(files)
            try:
                self.runtime.validate(self.storage.releases / digest)
            except DeployError as error:
                recorded(state, "failed", head=head, failed=head,
                         failure_reason=str(error), detail=f"{head}: {error}")
                return 1
            if digest != old:
                try:
                    self.runtime.validate(self.storage.releases / old)
                except DeployError as error:
                    raise DeployError(f"rollback release could not be validated: {error}") from None
            if self.github.head() != head:
                recorded(state, "pending", head=head, detail=f"{head}: main changed during staging")
                return 0
        except RateLimited as error:
            recorded(state, "pending", head=head, retry_after=error.until, detail=str(error))
            return 0
        except DeployError as error:
            recorded(state, "blocked", head=head, detail=str(error))
            return 1
        except (AttributeError, KeyError, TypeError, ValueError):
            recorded(state, "blocked", head=head, detail="invalid GitHub response")
            return 1

        previous = self.runtime.ready(old, legacy=(old == state["baseline"]))
        if not previous:
            recorded(state, "degraded", head=head, detail=f"{head}: existing support readiness missing")
            return 1
        if digest == old:
            recorded(state, "adopted", head=head, applied=head, failed=None,
                     detail=f"{head}: exact source already serving in a healthy invocation")
            return 0

        recorded(state, "switching", head=head, pending={"sha": head, "release": digest},
                 detail=f"{head}: activating")
        try:
            self.storage.point(digest)
            self.runtime.restart(digest, previous)
        except DeployError as error:
            return self.recover(state, retry, str(error))
        except OSError:
            return self.recover(state, retry, "release switch failed")
        recorded(state, "deployed", release=digest, applied=head, pending=None, failed=None,
                 detail=f"{head}: new invocation ready and observed")
        return 0


def operator_cli(storage, runtime, action, args):
    uid = os.geteuid()
    require(uid != 0 and uid == pwd.getpwnam("psa-support").pw_uid,
            "operator commands must run as psa-support")
    directory(INSTALL.parent)
    directory(INSTALL)
    with storage.lock(shared=True) as fd:
        digest = storage.pointer()
        storage.files(digest)
        instance = runtime.instance()
        if instance is not None:
            require(runtime.matches_release(instance, digest, legacy=True) and runtime.instance() == instance,
                    "running support invocation does not match the release pointer")
        environment = CLEAN_ENV.copy()
        if action == "check" and "DISCORD_BOT_TOKEN" in os.environ:
            environment["DISCORD_BOT_TOKEN"] = os.environ["DISCORD_BOT_TOKEN"]
        os.set_inheritable(fd, True)
        os.execve(PYTHON, (PYTHON, "-I", "-B", "-c", LAUNCH, str(storage.releases / digest),
                           *BOT_ARGS[:-1], action, *args), environment)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("bootstrap")
    sub.add_parser("run").add_argument("--retry-failed", action="store_true")
    operator = sub.add_parser("operator")
    operator.add_argument("command", choices=("check", "tickets", "update"))
    operator.add_argument("args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    os.umask(0o022)
    try:
        storage = Storage(STATE)
        if args.action == "operator":
            return operator_cli(storage, Runtime(), args.command, args.args)
        require(os.geteuid() == 0, "deployment controller requires root")
        directory(INSTALL.parent)
        directory(INSTALL)
        deployment = Deployment(storage, GitHub(), Runtime())
        with storage.lock(args.action == "bootstrap"):
            state = storage.load()
            if args.action == "bootstrap":
                deployment.bootstrap(state)
                return 0
            return deployment.run(state, args.retry_failed)
    except LockBusy as error:
        print(f"busy: {error}", flush=True)
        return 1 if args.action == "operator" else 0
    except DeployError as error:
        print(f"blocked: {error}", flush=True)
    except (OSError, ValueError, KeyError, TypeError):
        print("blocked: local deployment state or operation failed", flush=True)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
