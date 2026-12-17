#!/usr/bin/env python3
"""Floo sandbox network controls: block all, allow one domain, open control.

Creates three small sandboxes (keep-warm 0) in floo-org: --block-network,
--allow-domain example.com, and unrestricted. Each tries to fetch
https://example.com/ and https://pypi.org/ with an 8-second client
timeout, and runs a local compute check. Terminates all three.
No model calls.
"""
import json, os, subprocess, time

FLOO = os.path.expanduser("~/.local/bin/floo")
APP = os.environ.get("FLOO_APP", "burst-bench")
RATE_PER_S = (0.045 + 0.5 * 0.015) / 3600  # small: 1 vCPU, 512 MiB, listed

FETCH = (
    "import sys, time, urllib.request\n"
    "url = sys.argv[1]\n"
    "t0 = time.time()\n"
    "try:\n"
    "    r = urllib.request.urlopen(url, timeout=8)\n"
    "    print(f'OK {r.status} {len(r.read())} bytes in {time.time()-t0:.3f}s')\n"
    "except Exception as e:\n"
    "    print(f'FAIL {type(e).__name__}: {e} after {time.time()-t0:.3f}s')\n"
)


def run(args):
    t0 = time.perf_counter()
    p = subprocess.run([FLOO, "--json"] + args, capture_output=True, text=True, timeout=180)
    dt = round(time.perf_counter() - t0, 3)
    try:
        data = json.loads(p.stdout)
    except json.JSONDecodeError:
        data = {"raw_stdout": p.stdout[-500:]}
    return dt, p.returncode, data


def exec_cmd(sb, cmd):
    dt, rc, data = run(["sandboxes", "exec", sb, "--"] + cmd)
    d = data.get("data") or {}
    return {"wall_s": dt, "cli_rc": rc, "stdout": (d.get("stdout") or "").strip()[-300:],
            "stderr": (d.get("stderr") or "").strip()[-300:], "exit_code": d.get("exit_code")}


def main():
    _, _, org = run(["orgs", "list"])
    current = [o for o in org["data"]["orgs"] if o["current"]][0]
    assert current["slug"] == "floo-org", f"active org is {current['slug']}, refusing"

    modes = [("blocked", ["--block-network"]),
             ("allow_example", ["--allow-domain", "example.com"]),
             ("open", [])]
    out = {"org": "floo-org", "app": APP, "size": "small (1 vCPU, 512 MiB)",
           "keep_warm_s": 0, "rate_per_s_usd": RATE_PER_S, "modes": {}}
    total_wall = 0.0
    for name, extra in modes:
        dt, rc, data = run(["sandboxes", "create", "--app", APP, "--size", "small",
                            "--timeout", "600", "--keep-warm", "0",
                            "--tag", "task=network-guide"] + extra)
        sb = data["data"]["id"]
        rec = {"create_wall_s": dt}
        try:
            rec["fetch_example"] = exec_cmd(sb, ["python3", "-c", FETCH, "https://example.com/"])
            rec["fetch_pypi"] = exec_cmd(sb, ["python3", "-c", FETCH, "https://pypi.org/"])
            rec["local_compute"] = exec_cmd(sb, ["python3", "-c", "print(sum(range(100000)))"])
        finally:
            dt, rc, _ = run(["sandboxes", "terminate", "--yes-i-know-this-destroys-data", sb])
            rec["terminate_wall_s"], rec["terminate_rc"] = dt, rc
        total_wall += sum(rec[k]["wall_s"] for k in
                          ("fetch_example", "fetch_pypi", "local_compute"))
        out["modes"][name] = rec
        print(name, json.dumps(rec), flush=True)
    out["billed_exec_wall_s"] = round(total_wall, 3)
    out["modeled_cost_usd"] = round(total_wall * RATE_PER_S, 6)
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results.json")
    json.dump(out, open(path, "w"), indent=2)
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
