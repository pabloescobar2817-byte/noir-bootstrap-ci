"""Audit the exact packages that will be shipped. No maintainer scripts run."""
import hashlib
import io
import re
import subprocess as sp
import sys
import tarfile
import tempfile
from pathlib import Path, PurePosixPath

PREFIX = "data/data/com.noir.terminal/files/usr"
ABI = {
    "libandroid-shmem": "aarch64",
    "libtalloc": "aarch64",
    "proot": "aarch64",
    "proot-distro": "all",
}
VERSION = {
    "libandroid-shmem": "0.7",
    "libtalloc": "2.5.0",
    "proot": "5.1.107.105-1",
    "proot-distro": "5.11.0-1",
}
OLD = re.compile(rb"/data/(?:data|user(?:_de)?/\d+)/com\.termux(?:/|\x00)")
NETWORK = re.compile(rb"\b(?:curl|wget|git|pkg|apt(?:-get)?|pip[0-9.]*)\b[^\n]*\b(?:install|upgrade|update|https?)\b")
ELF = {
    "libandroid-shmem": ("lib/libandroid-shmem.so",),
    "libtalloc": ("lib/libtalloc.so.2.5.0",),
    "proot": ("bin/proot", "libexec/proot/loader", "libexec/proot/loader32"),
    "proot-distro": (),
}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def run(*args):
    return sp.check_output(args)


def load_tar(deb, flag):
    return tarfile.open(fileobj=io.BytesIO(run("dpkg-deb", flag, str(deb))), mode="r:")


def canonical(name):
    check(not name.startswith("/") and ".." not in name.split("/"), f"unexpected path {name}")
    return name.removeprefix("./").rstrip("/")


def audit_elf(name, data, members):
    with tempfile.NamedTemporaryFile() as f:
        f.write(data)
        f.flush()
        out = run("readelf", "-hlWd", f.name).decode()
    arch = "ARM" if name.endswith("/loader32") else "AArch64"
    check(re.search(rf"Machine:\s+{arch}\s*$", out, re.M), f"not {arch}: {name}")
    if name.endswith("/bin/proot"):
        check("/system/bin/linker64" in out, "not Android Bionic interpreter")
        check(f"/{PREFIX}/lib" in out, "missing NOIR library search path")
        for library in ("libtalloc.so.2", "libandroid-shmem.so"):
            check(f"[{library}]" in out, f"missing dependency {library}")
        for path in (f"/{PREFIX}/libexec/proot/loader", f"/{PREFIX}/tmp/"):
            check(path.encode() in data, f"missing compiled path {path}")
    if name.endswith("/libtalloc.so.2.5.0"):
        check("SONAME" in out and "[libtalloc.so.2]" in out, "unexpected talloc ABI")
        alias = members.get(PREFIX + "/lib/libtalloc.so.2")
        check(alias is not None and alias.issym(), "missing talloc ABI link")
    if name.endswith("/libandroid-shmem.so"):
        check(f"/{PREFIX}/tmp/".encode() in data, "missing NOIR shmem temp directory")
    check(not re.search(r"ld-linux|libc\.so\.6|GLIBC_[0-9]", out), "glibc linkage")


def audit_one(deb, pkg):
    payload = {}
    files = set()
    with load_tar(deb, "--fsys-tarfile") as tf:
        members = {}
        for member in tf.getmembers():
            name = canonical(member.name)
            check(name not in members, f"duplicate path {name}")
            members[name] = member
            if member.isdir():
                check(not name or PREFIX.startswith(name + "/") or name.startswith(PREFIX + "/")
                      or name == PREFIX, f"directory outside NOIR: {name}")
                continue
            check(name.startswith(PREFIX + "/"), f"entry outside NOIR: {name}")
            check(member.mode & 0o6000 == 0, f"setuid or setgid: {name}")
            files.add(name)
            if member.issym():
                base = "/".join(name.split("/")[:-1])
                target = member.linkname
                import posixpath
                target = posixpath.normpath(target if target.startswith("/") else "/" + base + "/" + target)
                check(target.startswith("/" + PREFIX + "/"), f"external link: {name}")
                continue
            check(member.isfile(), f"unexpected tar type: {name}")
            data = tf.extractfile(member).read()
            # Source comments may mention original Termux as documentation.
            scan = b"\n".join(line for line in data.splitlines() if not line.lstrip().startswith(b"#")) if name.endswith(".py") else data
            check(not OLD.search(scan), f"old Termux path: {name}")
            if data.startswith(b"\x7fELF"):
                check(name.removeprefix(PREFIX + "/") in ELF[pkg], f"unexpected ELF: {name}")
                audit_elf(name, data, {canonical(x.name): x for x in tf.getmembers()})
            if name in {f"{PREFIX}/bin/{exe}" for exe in ("pd", "proot-distro")} or name.endswith("/proot_distro/constants.py"):
                payload[name] = data
        for path in ELF[pkg]:
            check(PREFIX + "/" + path in files, f"missing ELF: {path}")
    with load_tar(deb, "--ctrl-tarfile") as control:
        for member in control.getmembers():
            name = canonical(member.name)
            if name in ("preinst", "postinst", "prerm", "postrm", "config", "triggers"):
                check(name in ("postinst", "prerm") and pkg == "proot-distro", f"unexpected hook: {pkg}/{name}")
                data = control.extractfile(member).read()
                check(data.startswith(b"#!/" + PREFIX.encode() + b"/bin/"), "non-NOIR hook interpreter")
                check(not OLD.search(data) and not NETWORK.search(data), "unsafe hook")
                sp.run(["bash", "-n"], input=data, check=True)
    if pkg == "proot-distro":
        for name in ("pd", "proot-distro"):
            check(payload[f"{PREFIX}/bin/{name}"].startswith(f"#!/{PREFIX}/bin/python3.14\n".encode()),
                  "wrong Python launcher")
        constants = next(v for k, v in payload.items() if k.endswith("/constants.py"))
        check(b'os.environ.get("TERMUX_APP__PACKAGE_NAME", "com.noir.terminal")' in constants,
              "wrong fallback package ID")
    return files


def main(directory):
    root = Path(directory)
    debs = {}
    used = set()
    for deb in sorted(root.glob("*.deb")):
        values = {k: run("dpkg-deb", "-f", str(deb), k).decode().strip()
                  for k in ("Package", "Architecture", "Version", "Depends", "Pre-Depends")}
        pkg = values["Package"]
        check(pkg in ABI and pkg not in debs, f"extra or duplicate package: {pkg}")
        check(values["Architecture"] == ABI[pkg] and values["Version"] == VERSION[pkg], f"metadata mismatch: {pkg}")
        dep = values["Depends"]
        expected = {"proot": {"libandroid-shmem", "libtalloc"}, "proot-distro": {"proot", "python"}}.get(pkg, set())
        check(not values["Pre-Depends"] and {v.split()[0] for v in dep.split(", ") if v} == expected,
              f"dependency closure changed: {pkg} {dep}")
        if pkg == "proot-distro":
            check(all(x in dep for x in ("python (>= 3.14)", "python (<< 3.15)")), "Python ABI constraint changed")
        files = audit_one(deb, pkg)
        check(not (used & files), f"package file collision: {pkg}")
        used |= files
        debs[pkg] = deb
        print(pkg, values["Version"], ABI[pkg], len(files), "files;", dep or "no dependencies")
    check(set(debs) == set(ABI), "incomplete package closure")
    with (root/"SHA256SUMS").open("x") as manifest:
        for deb in sorted(debs.values()):
            print(hashlib.file_digest(deb.open("rb"), "sha256").hexdigest(), "", deb.name, file=manifest)


if __name__ == "__main__":
    main(sys.argv[1])
