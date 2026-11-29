#!/usr/bin/env python3
"""A run's records without the paths of the machine that made them, or refused.

  python3 -I scripts/scrub_records.py [--check-only] [--skip NAME]... DIR [--map FROM=TO | --scratch DIR=TO]...

Every text file under DIR (any name, any depth: logs/, net/, zone/ ...) has each rule applied in the order given:
  --map FROM=TO      the literal prefix FROM (an absolute path ending in /) becomes TO (TO may be empty: a path
                     relative to the repository);
  --scratch DIR=TO   DIR/<one directory>/ becomes TO (a scratch directory whose subdirectories are named after
                     whoever made them).
A file is rewritten only if a rule changed it. Then every file is checked, text or not (an archive, .gz, .zst or
.tar, .xz, .bz2 or .zip, by what it holds, a tar member's name, link target and owner too; a symbolic link by its
target): none may contain a rule's FROM or DIR, a home directory (/home/<name> or /Users/<name>, with or without a
slash after it, /root), a process's own path (/proc/<number>, with or without a slash after it: a process id of the
machine), a scratch or worktree folder of this project's agents (spike/tmp/, ferrata-wt-, .claude/), or, in text, a
match of the regular expression in FERRATA_SCRUB_DENY if it is set (case-sensitive; names kept outside the
repository, such as cloud workspace names). Any of them: the file, the line and which pattern are listed (not the
text), exit 1.
--check-only: no file is rewritten. --skip NAME: DIR/NAME is neither rewritten nor checked (scratch that git ignores,
such as a run's work/).
"""
import argparse
import bz2
import gzip
import io
import lzma
import os
import posixpath
import re
import subprocess
import sys
import tarfile
import tempfile
import zipfile

# Where a path may start: not inside a longer name, or right after a JSON escape such as \n or \u000a (review rounds 10
# and 11: "a\n/proc/<pid>" and "a\n/home/<name>" started no match).
PATH_START = rb"(?:(?<![\w.-])|(?<=\\[nrtbf])|(?<=\\u[0-9a-fA-F]{4}))"


# JSON's complete escape grammar. Decode a surrogate pair together; an unpaired surrogate still becomes its code unit's
# bytes so matching cannot throw on a malformed string in a log. Invalid escapes are left as written.
JSON_ESCAPE = re.compile(rb'\\u([dD][89aAbB][0-9a-fA-F]{2})\\u([dD][c-fC-F][0-9a-fA-F]{2})'
                         rb'|\\u([0-9a-fA-F]{4})|\\(["/\\bfnrt])')
JSON_SIMPLE_ESCAPES = {b'"': b'"', b"/": b"/", b"\\": b"\\", b"b": b"\b", b"f": b"\f", b"n": b"\n",
                       b"r": b"\r", b"t": b"\t"}


def decode_json_escapes(data):
    def decoded(m):
        if m.group(4):
            return JSON_SIMPLE_ESCAPES[m.group(4)]
        if m.group(3):
            return chr(int(m.group(3), 16)).encode("utf-8", "surrogatepass")
        high, low = int(m.group(1), 16), int(m.group(2), 16)
        return chr(0x10000 + ((high - 0xd800) << 10) + low - 0xdc00).encode("utf-8")

    return JSON_ESCAPE.sub(decoded, data)


class _AtLine:  # a match found in a decoded line: report it at the original line's start
    def __init__(self, start):
        self._start = start

    def start(self):
        return self._start


JSON_DEPTH = 16  # nested JSON strings are decoded to a fixed point, but never without a work bound
JSON_MAX_BYTES = 4 * 1024 * 1024  # bound both the input line and every intermediate decoding


class JSONDecodeLimit(Exception):
    """A line whose JSON strings could not be decoded to a fixed point within the scrubber's bounds."""


def decoded_levels(line):
    """The line's successive JSON escape decodings, through its fixed point.

    More work after JSON_DEPTH decodings, or a line/intermediate over JSON_MAX_BYTES, is not clean: refuse it rather
    than silently checking only a prefix of the decoding chain.
    """
    if len(line) > JSON_MAX_BYTES:
        raise JSONDecodeLimit(f"JSON escape decoding exceeds its {JSON_MAX_BYTES}-byte size bound")
    out = []
    for _ in range(JSON_DEPTH):
        nxt = decode_json_escapes(line)
        if len(nxt) > JSON_MAX_BYTES:
            raise JSONDecodeLimit(f"JSON escape decoding exceeds its {JSON_MAX_BYTES}-byte size bound")
        if nxt == line:
            return out
        out.append(nxt)
        line = nxt
    if decode_json_escapes(line) != line:
        raise JSONDecodeLimit(f"JSON escape decoding exceeds its {JSON_DEPTH}-level depth bound")
    return out


def finditer_with_json_escapes(rx, data):
    """Match raw bytes, then each original line with all JSON string escapes decoded, at each level."""
    yield from rx.finditer(data)
    if b"\\" not in data:
        return
    offset = 0
    for line in data.split(b"\n"):
        if b"\\" in line and any(rx.search(d) is not None for d in decoded_levels(line)):
            yield _AtLine(offset)
        offset += len(line) + 1


class ProcPath:
    """A process's path, as spelt (lexically): each absolute path token (it may start right after an escape such as \\n
    or \\u000a and ends at a backslash or NUL, as in an escaped or C string; a full stop or colon right after it, as in
    a sentence or a traceback, is not part of it), read
    component by component from / (empty and `.` skipped, `..` one up, a process's root link /proc/self/root or
    /proc/thread-self/root back to /), that at any point is /proc/<number> (ASCII digits, then the component's end or a
    character that cannot continue a name: /proc/123..., /proc/123|x, /proc/123=x): it spells or reaches a process id of
    the machine (/proc/123/../cpuinfo spells one too). What only the kernel resolves (/proc/self/cwd/.., a descriptor's
    link, /proc/self/task/<tid>) is not followed. A line holding JSON escapes is also read with them decoded (\\u002e,
    \\/: a match there is reported at the line). Matches as a compiled pattern does (search, finditer), on the bytes."""
    token = re.compile(PATH_START + rb"/[^\s\"'`<>,;)\]}\\\x00]*")
    pid = re.compile(r"[0-9]+(?![\w-]|\.\w)", re.ASCII)
    @staticmethod
    def names_a_process(path):
        stack = []
        for part in path.split("/"):
            if part in ("", "."):
                continue
            if part == "..":
                if stack:
                    stack.pop()
                continue
            stack.append(part)
            if len(stack) == 2 and stack[0] == "proc" and ProcPath.pid.match(stack[1]):
                return True
            if len(stack) == 3 and stack[0] == "proc" and stack[1] in ("self", "thread-self") and stack[2] == "root":
                stack = []
        return False

    def finditer(self, data):
        yield from self._raw(data)
        if b"\\" in data:
            offset = 0
            for line in data.split(b"\n"):
                if b"\\" in line and any(next(self._raw(d), None) is not None for d in decoded_levels(line)):
                    yield _AtLine(offset)
                offset += len(line) + 1

    def _raw(self, data):
        for m in self.token.finditer(data):
            if b"proc" not in m.group(0):
                continue
            t = m.group(0).decode("utf-8", "replace")
            if len(t) > 1 and t[-1] in ".:" and t[-2].isalnum():
                t = t[:-1]
            if self.names_a_process(t):
                yield m

    def search(self, data):
        return next(self.finditer(data), None)


GENERIC = [  # (what, pattern, text only)
    # /home/<name> with or without a slash after it (HOME=/home/<name> is a path too); not inside a longer path segment.
    # A name may start with any escape but JSON's whitespace ones (review round 13); repeated separators spell the
    # same path (/home//alice), as decoding \/ in /home/\/alice makes it (lines are also matched decoded, below).
    ("a home directory", re.compile(PATH_START + rb"(?:/home|/Users)/+(?:\\[^nrtbf]|[^/\s\"'`:;,)\\])+|" + PATH_START + rb"/root(?![\w.-])"),
     False),
    ("an agent folder", re.compile(rb"spike/tmp/|ferrata-wt-|\.claude/"), False),
    # /proc/<pid> and /proc/<pid>/... (a browser's TMPDIR through /proc/PID/fd/N, say), however spelt (ProcPath);
    # /proc/cpuinfo, /proc/self/ and /proc/12ab name no process (reviews rounds 1 to 7, and the eighth).
    ("a process's path", ProcPath(), False),
]


class Rule(argparse.Action):
    def __call__(self, parser, ns, value, option):
        src, sep, dst = value.rpartition("=")
        if not sep or not src.startswith("/"):
            parser.error(f"{option} {value!r}: want /absolute/path=replacement")
        ns.rules.append((option, src, dst))


def rules_to_regex(rules):
    out = []
    for option, src, dst in rules:
        if option == "--map":
            out.append((re.compile(re.escape(src.encode())), dst.encode()))
        else:
            base = src.rstrip("/")
            out.append((re.compile(re.escape(base.encode()) + rb"/[^/\s\"'`]+/"), dst.encode()))
    return out


def deny_patterns(rules):
    pats = [(f"a path the rules map ({option})", re.compile(re.escape(src.rstrip("/").encode() + b"/")), False)
            for option, src, _ in rules]
    pats += GENERIC
    extra = os.environ.get("FERRATA_SCRUB_DENY", "")
    if extra:  # short names: text only, case as given (random binary bytes would match them now and then)
        pats.append(("a name in FERRATA_SCRUB_DENY", re.compile(extra.encode()), True))
    return pats


def is_text(data):
    if b"\0" in data:
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def write_same_mode(path, data):
    mode = os.stat(path).st_mode & 0o7777
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".scrub-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def members(name, data):
    """(name, bytes) of a file, or, for an archive, of what it holds (recursively; not its compressed bytes)."""
    if name.endswith(".gz"):
        yield from members(name[:-3], gzip.decompress(data))
    elif name.endswith(".zst"):
        out = subprocess.run(["zstd", "-dc"], input=data, capture_output=True, check=True).stdout
        yield from members(name[:-4], out)
    elif name.endswith(".xz"):
        yield from members(name[:-3], lzma.decompress(data))
    elif name.endswith(".bz2"):
        yield from members(name[:-4], bz2.decompress(data))
    elif name.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for i in z.infolist():
                yield f"{name}!{i.filename} (its name)", i.filename.encode()
                if not i.is_dir():
                    yield from members(f"{name}!{i.filename}", z.read(i))
    elif name.endswith(".tar") or name.endswith(".tgz"):
        with tarfile.open(fileobj=io.BytesIO(data)) as t:
            for m in t.getmembers():
                # A member's name, link target and owner are written into the archive too.
                yield f"{name}!{m.name} (its name)", m.name.encode()
                if m.linkname:
                    yield f"{name}!{m.name} (its link target)", m.linkname.encode()
                if m.uname or m.gname:
                    yield f"{name}!{m.name} (its owner)", f"{m.uname}:{m.gname}".encode()
                if m.isfile():
                    yield from members(f"{name}!{m.name}", t.extractfile(m).read())
    else:
        yield name, data


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("dir")
    ap.add_argument("--check-only", action="store_true")
    ap.add_argument("--skip", action="append", default=[], metavar="NAME")
    ap.add_argument("--map", action=Rule, dest="rules", metavar="FROM=TO")
    ap.add_argument("--scratch", action=Rule, dest="rules", metavar="DIR=TO")
    ap.set_defaults(rules=[])
    a = ap.parse_args()
    root = os.path.abspath(a.dir)
    if not os.path.isdir(root):
        ap.error(f"{a.dir}: not a directory")
    subs, deny = rules_to_regex(a.rules), deny_patterns(a.rules)
    skip = {os.path.join(root, n.strip("/")) for n in a.skip}
    files, links = [], []
    for d, dirs, fs in os.walk(root):
        dirs[:] = sorted(x for x in dirs if os.path.join(d, x) not in skip)
        for f in sorted(fs) + [x for x in dirs if os.path.islink(os.path.join(d, x))]:
            path = os.path.join(d, f)
            if path in skip:
                continue
            (links if os.path.islink(path) else files).append(path)
    rewritten, found = 0, []
    for path in links:  # never followed nor rewritten: their targets are checked
        target = os.readlink(path).encode()
        rel = os.path.relpath(path, root)
        try:
            for label, rx, _text_only in deny:
                if next(finditer_with_json_escapes(rx, target), None) is not None:
                    found.append(f"{rel} (a symbolic link's target): {label}")
                    break
        except JSONDecodeLimit as e:
            found.append(f"{rel} (a symbolic link's target): {e}")
    for path in files:
        with open(path, "rb") as f:
            data = f.read()
        if not a.check_only and is_text(data):
            new = data
            for rx, dst in subs:
                new = rx.sub(lambda _m, d=dst: d, new)
            if new != data:
                write_same_mode(path, new)
                rewritten += 1
                data = new
        rel = os.path.relpath(path, root)
        try:
            for name, body in members(rel, data):
                text = is_text(body)
                limited = False  # a line past the decoding bounds: refused once for this member, the rest still checked
                for label, rx, text_only in deny:
                    if text_only and not text:
                        continue
                    try:
                        for m in finditer_with_json_escapes(rx, body):
                            line = body.count(b"\n", 0, m.start()) + 1
                            found.append(f"{name}:{line}: {label}")
                            break
                    except JSONDecodeLimit as e:
                        if not limited:
                            found.append(f"{name}: {e}")
                            limited = True
        except JSONDecodeLimit as e:
            found.append(f"{rel}: {e}")
        except (OSError, EOFError, tarfile.TarError, subprocess.CalledProcessError, gzip.BadGzipFile, lzma.LZMAError,
                zipfile.BadZipFile) as e:
            found.append(f"{rel}: cannot be opened to check ({type(e).__name__})")
    mode = "checked" if a.check_only else f"scrubbed ({rewritten} rewritten)"
    print(f"scrub_records: {len(files) + len(links)} files under {os.path.basename(root)} {mode}; "
          f"{'none names this machine' if not found else str(len(found)) + ' finding(s)'}")
    for line in found:
        print(f"scrub_records: REFUSED {line}", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
