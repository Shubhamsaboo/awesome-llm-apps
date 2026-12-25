"""Boot, freeze, fork and delete gVisor sandboxes on this machine."""

import hashlib
import json
import os
import platform
import posixpath
import shutil
import subprocess
import tarfile
import tempfile
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / ".cache"
RUNSC = CACHE / "gvisor" / "runsc"
IMAGE = "fork-your-agent"
# The same gVisor release that Agent Substrate v1.1.0 pins.
RELEASE = "20261207.3"
SHA256 = "726ecf696617ed84779827efee8ba56c232c96b3954ed8e8dbbfca572c309b14"
URL = f"https://storage.googleapis.com/gvisor/releases/release/{RELEASE}/x86_64/gvisor.tar.zstd"
WORKSPACE = "/home/agent/workspace"
FLAGS = (
    "-network=none",
    "-ignore-cgroups",
    "-overlay2=all:memory",
    "-host-settings=ignore",
)


def contained(member):
    """Keep image links inside the unpacked folder, as they are in a container."""
    if member.issym():
        here = posixpath.dirname(posixpath.normpath("/" + member.name))
        target = posixpath.normpath(posixpath.join(here, member.linkname))
        return member.replace(linkname=posixpath.relpath(target, here), deep=False)
    return member


def setup():
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        raise RuntimeError("Live runs need Linux x86-64. python3 app.py works anywhere.")
    if os.geteuid() != 0:
        raise RuntimeError("Live runs need root, because gVisor creates namespaces.")
    CACHE.mkdir(exist_ok=True)
    if not RUNSC.exists():
        import zstandard

        print(f"Downloading gVisor {RELEASE}.", flush=True)
        with urllib.request.urlopen(URL, timeout=60) as response:
            data = response.read()
        if hashlib.sha256(data).hexdigest() != SHA256:
            raise RuntimeError("The gVisor download does not match its pinned hash.")
        partial = CACHE / "gvisor.partial"
        shutil.rmtree(partial, ignore_errors=True)
        with zstandard.ZstdDecompressor().stream_reader(data) as raw:
            with tarfile.open(fileobj=raw, mode="r|") as archive:
                archive.extractall(partial, filter="tar")
        partial.rename(RUNSC.parent)
    print("Building the agent image.", flush=True)
    build = ["docker", "build", "-q", "-t", IMAGE]
    if bundle := os.environ.get("BUILD_CA_BUNDLE"):
        build += ["--network=host", "--secret", f"id=ca,src={bundle}"]
        build += ["--build-arg", "HTTPS_PROXY"]
    subprocess.run([*build, str(ROOT / "sandbox")], check=True, timeout=900)
    container = subprocess.check_output(["docker", "create", IMAGE], text=True).strip()
    rootfs = CACHE / "rootfs"
    shutil.rmtree(rootfs, ignore_errors=True)
    try:
        with subprocess.Popen(
            ["docker", "export", container], stdout=subprocess.PIPE
        ) as export:
            with tarfile.open(fileobj=export.stdout, mode="r|") as archive:
                archive.extractall(
                    rootfs, filter=lambda m, p: tarfile.tar_filter(contained(m), p)
                )
    finally:
        subprocess.run(["docker", "rm", container], stdout=subprocess.DEVNULL)
    print("Ready. Next: fork.py run")


@contextmanager
def scratch():
    """A folder for one run. Sandboxes must be deleted before it closes."""
    with tempfile.TemporaryDirectory(prefix="fork-", dir=CACHE) as folder:
        try:
            yield Path(folder)
        finally:
            # With no network, runsc keeps an empty namespace mounted here.
            handle = Path(folder) / "state" / "null-netns"
            if handle.is_mount():
                subprocess.run(["umount", handle], check=True, timeout=30)


def spec(rootfs, model):
    return {
        "ociVersion": "1.2.1",
        "hostname": "agent",
        "process": {
            "user": {"uid": 1000, "gid": 1000},
            "cwd": WORKSPACE,
            "args": "python -m uvicorn actor:app --app-dir /opt --port 8080 --no-access-log".split(),
            "env": [
                "PATH=/usr/local/bin:/usr/bin:/bin",
                "HOME=/home/agent",
                "ANTIGRAVITY_HOME=/home/agent",
                "PYTHONDONTWRITEBYTECODE=1",
                "GEMINI_MODEL=" + model,
            ],
        },
        "root": {"path": str(rootfs)},
        "mounts": [
            {"destination": "/proc", "type": "proc", "source": "proc"},
            {"destination": "/dev", "type": "tmpfs", "source": "tmpfs"},
            {"destination": "/tmp", "type": "tmpfs", "source": "tmpfs"},
        ],
        "linux": {
            "namespaces": [
                {"type": kind} for kind in ("pid", "network", "ipc", "uts", "mount")
            ]
        },
    }


class Sandbox:
    def __init__(self, folder, name, model):
        self.name = name
        self.bundle = folder / name
        self.bundle.mkdir(parents=True)
        self.base = [str(RUNSC), f"-root={folder / 'state'}", *FLAGS]
        config = spec(CACHE / "rootfs", model)
        (self.bundle / "config.json").write_text(json.dumps(config))

    def _start(self, verb, *extra):
        # A detached sandbox keeps these streams, so use a file, not a pipe.
        log = self.bundle / "log"
        with log.open("wb") as stream:
            result = subprocess.run(
                [*self.base, verb, "-detach", f"-bundle={self.bundle}", *extra, self.name],
                stdin=subprocess.DEVNULL,
                stdout=stream,
                stderr=stream,
                timeout=90,
            )
        if result.returncode:
            raise RuntimeError(f"{self.name}: {log.read_text()[-800:]}")
        deadline = time.monotonic() + 45
        while True:
            try:
                return json.loads(self.call("GET", "/status")[1])
            except (RuntimeError, ValueError):
                if time.monotonic() > deadline:
                    raise
                time.sleep(0.1)

    def boot(self):
        return self._start("run")

    def fork_from(self, image):
        return self._start("restore", f"-image-path={image}")

    def freeze(self, image):
        """Write memory and files to disk, then stop the sandbox."""
        image.mkdir()
        self._checked("checkpoint", f"-image-path={image}", self.name)
        self.delete()
        return sum(path.stat().st_size for path in image.iterdir())

    def _checked(self, *args, stdin=b"", timeout=60):
        result = subprocess.run(
            [*self.base, *args], input=stdin, capture_output=True, timeout=timeout
        )
        if result.returncode:
            raise RuntimeError(f"{self.name}: {result.stderr[-800:].decode()}")
        return result.stdout

    def call(self, method, path, body=b""):
        output = self._checked(
            "exec", self.name, "python", "/opt/client.py", method, path,
            stdin=body, timeout=260,
        )  # fmt: skip
        status, _, data = output.partition(b"\n")
        return int(status), data

    def command(self, *args):
        result = subprocess.run(
            [*self.base, "exec", f"-cwd={WORKSPACE}", self.name, *args],
            capture_output=True,
            timeout=60,
        )
        return result.returncode, (result.stdout + result.stderr).decode()

    def delete(self):
        subprocess.run([*self.base, "delete", "-force", self.name], capture_output=True)
