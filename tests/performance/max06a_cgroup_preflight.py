"""Private MAX06A infrastructure preflight; never runs a numerical solver."""

import argparse
import concurrent.futures
from contextlib import contextmanager
import ctypes
import hashlib
import json
import os
from pathlib import Path
import pwd
import stat
import subprocess
import sys
import tempfile
import time

INTERVAL = 0.025
N = 40
CHROME_NAMES = {
    "chrome",
    "chromium",
    "chromium-browser",
    "chrome-headless-shell",
    "headless_shell",
}


def require(ok, label):
    if not ok:
        raise RuntimeError(label)


def wait(predicate, seconds=5):
    deadline = time.monotonic() + seconds
    while not predicate():
        require(time.monotonic() < deadline, "deadline")
        time.sleep(0.01)


@contextmanager
def directory_fd(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        yield fd
    finally:
        os.close(fd)


def read_at(fd, name, limit=65536, owner=None):
    child = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    try:
        st = os.fstat(child)
        require(stat.S_ISREG(st.st_mode), "not a regular file")
        if owner is not None:
            require(
                st.st_uid == owner and st.st_nlink == 1 and st.st_size <= limit,
                "invalid marker",
            )
        raw = bytearray()
        while True:
            block = os.read(child, min(4096, limit + 1 - len(raw)))
            if not block:
                break
            raw.extend(block)
            require(len(raw) <= limit, "read exceeds bounded size")
        return raw.decode()
    finally:
        os.close(child)


def state_fd(fd):
    s = read_at(fd, "stat").rsplit(")", 1)[1].split()
    return s[0], int(s[19]), int(s[1])


def group_fd(fd):
    rows = read_at(fd, "cgroup").splitlines()
    require(len(rows) == 1 and rows[0].startswith("0::/"), "not unified cgroup")
    return rows[0][3:]


def proc_state(pid):
    with directory_fd(f"/proc/{pid}") as fd:
        return state_fd(fd)


def cg_name(pid):
    with directory_fd(f"/proc/{os.getpid() if pid == 'self' else pid}") as fd:
        return group_fd(fd)


def assert_identity(fd, cg, uid):
    require(
        group_fd(fd) == "/" + str(cg.relative_to("/sys/fs/cgroup")), "wrong membership"
    )
    rows = dict(
        line.split(":", 1) for line in read_at(fd, "status").splitlines() if ":" in line
    )
    require(all(int(x) == uid for x in rows["Uid"].split()), "unexpected member UID")
    gid = pwd.getpwuid(uid).pw_gid
    require(all(int(x) == gid for x in rows["Gid"].split()), "unexpected member GID")
    require(rows["NoNewPrivs"].strip() == "1", "unexpected member NNP")
    return state_fd(fd)


def mark_at(fd, name):
    require(name in {"stop", "release"}, "invalid marker name")
    f = os.open(
        name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=fd
    )
    try:
        os.write(f, b"ready")
    finally:
        os.close(f)


def members(cg):
    return {int(x) for x in (cg / "cgroup.procs").read_text().split()}


def populated(cg):
    return (
        dict(line.split() for line in (cg / "cgroup.events").read_text().splitlines())[
            "populated"
        ]
        == "1"
    )


def empty(cg):
    return not populated(cg) and not members(cg)


def start(cg, uid, script, mode, directory, chromium):
    user = pwd.getpwuid(uid)

    def enter():
        (cg / "cgroup.procs").write_text(str(os.getpid()))
        os.setgroups([])
        os.setgid(user.pw_gid)
        os.setuid(uid)
        require(
            os.getresuid() == (uid,) * 3
            and os.getresgid() == (user.pw_gid,) * 3
            and not os.getgroups(),
            "privilege drop failed",
        )
        require(
            ctypes.CDLL(None, use_errno=True).prctl(38, 1, 0, 0, 0) == 0,
            "no-new-privs failed",
        )

    env = {"HOME": user.pw_dir, "PATH": os.defpath, "PYTHONUNBUFFERED": "1"}
    return subprocess.Popen(
        [
            sys.executable,
            str(script),
            "--child",
            mode,
            "--directory",
            str(directory),
            "--chromium",
            str(chromium),
        ],
        preexec_fn=enter,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def mark(path, text="ready"):
    tmp = path.with_name("ready.tmp")
    with tmp.open("x") as f:
        f.write(text)
    tmp.rename(path)


def tree_child(directory, mode):
    read_fd, write_fd = os.pipe()
    intermediary = os.fork()
    if intermediary == 0:
        os.close(read_fd)
        detached = os.fork()
        if detached == 0:
            os.setsid()
            os.write(write_fd, str(os.getpid()).encode())
            os.close(write_fd)
            wait(lambda: (directory / "stop").exists(), 10)
            os._exit(0)
        os._exit(0)
    os.close(write_fd)
    with os.fdopen(read_fd) as f:
        detached = int(f.read())
    # Intentionally retain intermediate zombie to witness why exe is not ownership.
    wait(lambda: proc_state(intermediary)[0] == "Z")
    mark(directory / "ready", json.dumps([intermediary, detached]))
    wait(lambda: (directory / "release").exists())
    os.waitpid(intermediary, 0)
    if mode == "natural":
        # Root supervisor sends stop before release, then waits cgroup empty.
        pass


def browser_child(directory, chromium):
    from playwright.sync_api import sync_playwright
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import threading

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = (
                b"self.onmessage=()=>postMessage('ok');"
                if self.path == "/worker.js"
                else b"<html><body>preflight</body></html>"
            )
            self.send_response(200)
            self.send_header("Cache-Control", "no-store")
            self.send_header(
                "Content-Type",
                "application/javascript" if self.path == "/worker.js" else "text/html",
            )
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    require(os.getuid() != 0, "browser unexpectedly root")
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with (
                sync_playwright() as pw,
                pw.chromium.launch(executable_path=str(chromium)) as browser,
            ):
                with browser.new_context(service_workers="block") as context:
                    page = context.new_page()
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    require(
                        page.evaluate("""() => new Promise((resolve,reject)=>{
                       const w=new Worker('/worker.js');
                       w.onmessage=e=>resolve(e.data); w.onerror=reject; w.postMessage(1);
                    })""")
                        == "ok",
                        "local worker failed",
                    )
                    mark(directory / "ready", browser.version)
                    wait(lambda: (directory / "stop").exists(), 15)
        finally:
            server.shutdown()
            thread.join()


def capture_members(cg, uid):
    ids = {}
    browser = {}
    for pid in members(cg):
        with directory_fd(f"/proc/{pid}") as fd:
            before = assert_identity(fd, cg, uid)
            require(before[0] != "Z", "zombie in active sample")
            exe = Path(os.readlink("exe", dir_fd=fd)).name
            after = assert_identity(fd, cg, uid)
            require(after[0] != "Z" and after[1:] == before[1:], "identity changed")
            ids[pid] = before[1]
            if exe in CHROME_NAMES:
                browser[pid] = before[1]
    return ids, browser


def memory(cg, uid, pid, identity):
    require(pid in members(cg), "member left before smaps")
    with directory_fd(f"/proc/{pid}") as fd:
        before = assert_identity(fd, cg, uid)
        require(before[1] == identity, "identity changed before smaps")
        result = {}
        for line in read_at(fd, "smaps_rollup").splitlines():
            if line.startswith(("Rss:", "Pss:")):
                key, value, unit = line.split()
                require(unit == "kB", "unexpected smaps unit")
                result[key] = int(value)
        require(set(result) == {"Rss:", "Pss:"}, "incomplete smaps")
        after = assert_identity(fd, cg, uid)
        require(
            before[0] != "Z"
            and after[0] != "Z"
            and after[1:] == before[1:]
            and pid in members(cg),
            "identity changed after smaps",
        )
        return result


def sample(cg, uid, pool):
    started = time.monotonic()
    before, browser = capture_members(cg, uid)
    require(bool(browser), "no Chromium processes found")
    tasks = [pool.submit(memory, cg, uid, pid, ident) for pid, ident in browser.items()]
    values = [task.result() for task in tasks]
    require(
        capture_members(cg, uid) == (before, browser),
        "membership changed during sample",
    )
    completed = time.monotonic()
    return (
        started,
        completed,
        len(browser),
        sum(x["Rss:"] for x in values),
        sum(x["Pss:"] for x in values),
    )


def teardown(cg, proc, report):
    if not empty(cg):
        # Cleanup is never success evidence.
        report["forced_cleanup"] = True
        (cg / "cgroup.kill").write_text("1")
        wait(lambda: empty(cg))
    if proc is not None:
        proc.wait(timeout=5)
    cg.rmdir()


def run_case(root, uid, script, mode, chromium, summary):
    cg = root / mode
    cg.mkdir()
    require(
        cg.stat().st_uid == 0 and (cg / "cgroup.procs").stat().st_uid == 0,
        "leaf not root-owned",
    )
    require(
        (cg.stat().st_mode & 0o022) == 0
        and ((cg / "cgroup.procs").stat().st_mode & 0o022) == 0,
        "leaf permits migration",
    )
    require(empty(cg), "leaf not initially empty")
    report = {"forced_cleanup": False, "passed": False}
    summary[mode] = report
    proc = None
    parent = Path(tempfile.mkdtemp(prefix="cl-preflight-"))
    parent.chmod(0o711)
    directory = parent / "markers"
    directory.mkdir(mode=0o700)
    os.chown(directory, uid, pwd.getpwuid(uid).pw_gid)
    parent_fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    child_fd = os.open(
        "markers", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent_fd
    )

    def check_dirs():
        for fd, path, owner in ((parent_fd, parent, 0), (child_fd, directory, uid)):
            a, b = os.fstat(fd), path.lstat()
            require(
                (a.st_dev, a.st_ino) == (b.st_dev, b.st_ino)
                and a.st_uid == owner
                and stat.S_ISDIR(b.st_mode),
                "marker dir identity changed",
            )
        require(os.fstat(parent_fd).st_mode & 0o022 == 0, "marker parent writable")

    def ready():
        check_dirs()
        try:
            os.stat("ready", dir_fd=child_fd, follow_symlinks=False)
            return True
        except FileNotFoundError:
            return False

    check_dirs()
    try:
        proc = start(cg, uid, script, mode, directory, chromium)
        wait(lambda: ready() or proc.poll() is not None, 25)
        require(proc.poll() is None and populated(cg), "child exited before ready")
        require(proc.pid in members(cg), "root child not a member")
        with directory_fd(f"/proc/{proc.pid}") as fd:
            assert_identity(fd, cg, uid)
        check_dirs()
        ready_text = read_at(child_fd, "ready", 128, uid)
        if mode == "browser":
            version = ready_text
            require(version == "151.0.7922.34", "browser version differs")
            report["browser_version"] = "151.0.7922.34"
            with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
                baseline = sample(cg, uid, pool)
                start_at = time.monotonic()
                rows = []
                for i in range(N):
                    time.sleep(max(0.0, start_at + i * INTERVAL - time.monotonic()))
                    rows.append(sample(cg, uid, pool))
                end_at = time.monotonic()
            starts = [start_at] + [r[0] for r in rows] + [end_at]
            gap = max(b - a for a, b in zip(starts, starts[1:]))
            duration = max(r[1] - r[0] for r in [baseline, *rows])
            report.update(
                sample_count=len(rows),
                baseline_valid=True,
                max_gap_s=gap,
                max_read_s=duration,
                browser_members_min=min(r[2] for r in rows),
                observed_rss_kib=max(r[3] for r in rows),
                observed_pss_kib=max(r[4] for r in rows),
            )
            require(
                gap <= 2 * INTERVAL and duration <= INTERVAL, "resource cadence failed"
            )
            mark_at(child_fd, "stop")
        else:
            z, detached = json.loads(ready_text)
            require(
                type(z) is int
                and type(detached) is int
                and min(z, detached) > 1
                and len({z, detached, proc.pid}) == 3,
                "invalid ready pid",
            )
            require(detached in members(cg), "detached process escaped")
            # Zombies may be absent from cgroup.procs. First verify pinned cgroup
            # membership, then exact own-parent relation, nonroot credentials/state.
            with directory_fd(f"/proc/{z}") as fd:
                zombie = assert_identity(fd, cg, uid)
                require(
                    zombie[0] == "Z" and zombie[2] == proc.pid,
                    "controlled zombie not observed",
                )
            with directory_fd(f"/proc/{detached}") as fd:
                detached_identity = assert_identity(fd, cg, uid)[1]
            report["zombie_observed"] = True
            report["detached_owned"] = True
            if mode == "natural":
                mark_at(child_fd, "stop")
            mark_at(child_fd, "release")
        report["child_rc"] = proc.wait(timeout=15)
        require(report["child_rc"] == 0, "child failed")
        if mode == "survivor":
            require(populated(cg) and detached in members(cg), "survivor not detected")
            with directory_fd(f"/proc/{detached}") as fd:
                require(
                    assert_identity(fd, cg, uid)[1] == detached_identity,
                    "survivor identity changed",
                )
            report["survivor_detected"] = True
            mark_at(child_fd, "stop")
        wait(lambda: empty(cg), 5)
        report["verified_empty"] = True
    finally:
        try:
            teardown(cg, proc, report)
            check_dirs()
            require(
                set(os.listdir(child_fd)) <= {"ready", "ready.tmp", "stop", "release"},
                "unexpected marker name",
            )
            for marker in ("ready", "ready.tmp", "stop", "release"):
                try:
                    os.unlink(marker, dir_fd=child_fd)
                except FileNotFoundError:
                    pass
            os.rmdir("markers", dir_fd=parent_fd)
            parent.rmdir()
        finally:
            os.close(child_fd)
            os.close(parent_fd)
    report["passed"] = True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--child", choices=["natural", "survivor", "browser"])
    parser.add_argument("--directory", type=Path)
    parser.add_argument("--chromium", type=Path, required=True)
    parser.add_argument("--uid", type=int)
    args = parser.parse_args()
    if args.child:
        leaf = Path("/sys/fs/cgroup") / cg_name("self").lstrip("/")
        uid, gid = os.getuid(), os.getgid()
        require(
            uid > 0
            and gid > 0
            and os.getresuid() == (uid,) * 3
            and os.getresgid() == (gid,) * 3
            and not os.getgroups(),
            "child credentials invalid",
        )
        require(
            ctypes.CDLL(None, use_errno=True).prctl(39, 0, 0, 0, 0) == 1,
            "no-new-privs not set",
        )
        for ancestor in (leaf, *leaf.parents):
            if ancestor == Path("/sys/fs"):
                break
            require(
                not os.access(ancestor, os.W_OK)
                and not os.access(ancestor / "cgroup.procs", os.W_OK),
                "child can alter cgroup",
            )
        if args.child == "browser":
            browser_child(args.directory, args.chromium)
        else:
            tree_child(args.directory, args.child)
        return
    require(
        os.getuid() == 0 and args.uid and args.uid > 0,
        "requires dedicated runner root supervisor",
    )
    scope = cg_name("self")
    require(
        scope.startswith("/system.slice/cl-max06a-preflight-")
        and scope.endswith(".service"),
        "unexpected unit",
    )
    root = Path("/sys/fs/cgroup") / scope.lstrip("/")
    require((root / "cgroup.controllers").is_file(), "missing v2")
    require(members(root) == {os.getpid()}, "scope contains unrelated processes")
    # No controller writes: use existing effective limits only.
    summary = {
        "scope": "preflight_only",
        "source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "chromium_sha256": hashlib.sha256(args.chromium.read_bytes()).hexdigest(),
        "cgroup_v2": True,
        "browser_nonroot": True,
        "controller_writes": False,
    }
    try:
        for mode in ("natural", "survivor", "browser"):
            run_case(
                root, args.uid, Path(__file__).resolve(), mode, args.chromium, summary
            )
    except Exception as exc:
        # Safe summary only: no exception strings with paths/PIDs.
        summary["failure_type"] = (
            type(exc).__name__
            if type(exc)
            in {
                RuntimeError,
                OSError,
                PermissionError,
                FileNotFoundError,
                ValueError,
                subprocess.TimeoutExpired,
            }
            else "Other"
        )
        if (
            type(exc) is RuntimeError
            and exc.args
            and isinstance(exc.args[0], str)
            and exc.args[0]
            in {
                "deadline",
                "resource cadence failed",
                "membership changed during sample",
                "no Chromium processes found",
                "child exited before ready",
                "survivor not detected",
                "wrong membership",
                "identity changed",
                "child failed",
                "browser version differs",
            }
        ):
            summary["failure_reason"] = exc.args[0]
        raise SystemExit(1)
    finally:
        print(json.dumps(summary, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
