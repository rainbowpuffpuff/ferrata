#!/usr/bin/env python3
"""The sockets of chosen processes, sampled from /proc: RFP-022 U.3's outside check that the daemon modules' own
processes open no connection to LEZ or Ethereum (run.sh, criterion E).

    python3 -I sockets.py --out FILE [--every SECONDS] [--path-prefix DIR] [--children] NAME=MODULE...

Each NAME=MODULE names the Logos Core module host process `logos_host ... --name MODULE ...` (its own process: a
module's threads share its sockets). With --path-prefix, only a host whose module (`--path`) lies under DIR: this
run's Logos Core, not another one on the machine that loads a module of the same name. With --children, also every
process descended from such a host (a module that runs `curl`, as ferrata_attestor_module does for the Logos
Blockchain node): its sockets count as the host's, and the summary names the commands seen (`children`). Every SECONDS (default 0.2) until SIGTERM or SIGINT: each matching process's
socket inodes (/proc/PID/fd), looked up in /proc/net/{tcp,tcp6,udp,udp6} (TCP and UDP, with their local and remote
addresses and TCP state) and /proc/net/unix (Unix sockets: Logos Core's own IPC, counted only). FILE gets one JSON
line per socket the first time it is seen (time, name, pid, proto, local, remote, state), then at exit a summary line
(`"summary": true`): per name the processes seen, the samples taken, and every TCP or UDP remote endpoint seen.
A sample can miss a connection opened and closed between two samples; the run's module-call counts are the other
half of the check. Standard library only.
"""
import argparse
import ipaddress
import json
import os
import signal
import sys
import time

TCP_STATES = {"01": "ESTABLISHED", "02": "SYN_SENT", "03": "SYN_RECV", "04": "FIN_WAIT1", "05": "FIN_WAIT2",
              "06": "TIME_WAIT", "07": "CLOSE", "08": "CLOSE_WAIT", "09": "LAST_ACK", "0A": "LISTEN", "0B": "CLOSING"}


def addr(hexpair):
    ip, port = hexpair.split(":")
    if len(ip) == 8:
        b = bytes.fromhex(ip)[::-1]
        return f"{b[0]}.{b[1]}.{b[2]}.{b[3]}:{int(port, 16)}"
    b = b"".join(bytes.fromhex(ip[i:i + 8])[::-1] for i in range(0, 32, 8))
    return f"[{ipaddress.IPv6Address(b)}]:{int(port, 16)}"


def net_table():
    """inode -> (proto, local, remote, state) for every TCP and UDP socket of the network namespace."""
    rows = {}
    for proto in ("tcp", "tcp6", "udp", "udp6"):
        try:
            with open(f"/proc/net/{proto}") as f:
                next(f)
                for line in f:
                    p = line.split()
                    state = TCP_STATES.get(p[3], p[3]) if proto.startswith("tcp") else ""
                    rows[p[9]] = (proto, addr(p[1]), addr(p[2]), state)
        except OSError:
            pass
    unix = set()
    try:
        with open("/proc/net/unix") as f:
            next(f)
            for line in f:
                p = line.split()
                if len(p) >= 7:
                    unix.add(p[6])
    except OSError:
        pass
    return rows, unix


def module_of(pid, prefix=None):
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            argv = [a.decode(errors="replace") for a in f.read().split(b"\0") if a]
    except OSError:
        return None
    if not argv or not os.path.basename(argv[0]).startswith("logos_host"):
        return None
    opts = {argv[i]: argv[i + 1] for i in range(len(argv) - 1) if argv[i].startswith("--")}
    if prefix and not opts.get("--path", "").startswith(prefix):
        return None
    return opts.get("--name")


def parents():
    """pid -> parent pid, for every process (from /proc/PID/stat; the command name may hold spaces and parentheses)."""
    out = {}
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open(f"/proc/{pid}/stat") as f:
                st = f.read()
            out[pid] = st[st.rindex(")") + 2:].split()[1]
        except (OSError, ValueError, IndexError):
            pass
    return out


def comm(pid):
    try:
        with open(f"/proc/{pid}/comm") as f:
            return f.read().strip()
    except OSError:
        return "?"


def socket_inodes(pid):
    out = set()
    try:
        for fd in os.listdir(f"/proc/{pid}/fd"):
            try:
                t = os.readlink(f"/proc/{pid}/fd/{fd}")
            except OSError:
                continue
            if t.startswith("socket:["):
                out.add(t[8:-1])
    except OSError:
        pass
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--every", type=float, default=0.2)
    ap.add_argument("--path-prefix", default=None)
    ap.add_argument("--children", action="store_true", help="also the processes descended from each host")
    ap.add_argument("names", nargs="+", help="NAME=MODULE")
    a = ap.parse_args()
    wanted = dict(n.split("=", 1) for n in a.names)  # name -> module
    by_module = {m: n for n, m in wanted.items()}
    seen = set()
    summary = {n: {"module": m, "pids": set(), "samples": 0, "remotes": set(), "unixSockets": 0, "children": set()}
               for n, m in wanted.items()}
    stop = []
    signal.signal(signal.SIGTERM, lambda *_: stop.append(1))
    signal.signal(signal.SIGINT, lambda *_: stop.append(1))
    with open(a.out, "a", buffering=1) as out:
        while not stop:
            rows, unix = net_table()
            hosts = {}
            for pid in filter(str.isdigit, os.listdir("/proc")):
                name = by_module.get(module_of(pid, a.path_prefix) or "")
                if name is not None:
                    hosts[pid] = name
            procs = [(pid, name, False) for pid, name in hosts.items()]
            if a.children and hosts:
                pp = parents()
                for pid in pp:
                    up, depth = pp.get(pid), 0
                    while up and up not in hosts and depth < 32:
                        up, depth = pp.get(up), depth + 1
                    if up in hosts and pid not in hosts:
                        procs.append((pid, hosts[up], True))
            for pid, name, child in procs:
                s = summary[name]
                if child:
                    s["children"].add(comm(pid))
                else:
                    s["pids"].add(int(pid))
                    s["samples"] += 1
                inodes = socket_inodes(pid)
                s["unixSockets"] = max(s["unixSockets"], len(inodes & unix))
                for ino in inodes:
                    row = rows.get(ino)
                    if row is None:
                        continue
                    proto, local, remote, state = row
                    if not remote.endswith(":0"):
                        s["remotes"].add(f"{proto} {remote}")
                    key = (name, pid, ino, state)
                    if key in seen:
                        continue
                    seen.add(key)
                    line = {"t": round(time.time(), 2), "name": name, "pid": int(pid), "proto": proto, "local": local,
                            "remote": remote, "state": state}
                    if child:
                        line["child"] = comm(pid)
                    out.write(json.dumps(line) + "\n")
            time.sleep(a.every)
        out.write(json.dumps({"summary": True, "t": round(time.time(), 2), "names": {
            n: {"module": s["module"], "pids": sorted(s["pids"]), "samples": s["samples"],
                "remotes": sorted(s["remotes"]), "maxUnixSockets": s["unixSockets"],
                "children": sorted(s["children"])} for n, s in summary.items()}}) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
