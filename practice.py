"""Run main.py, the BTC pair or the multi-asset basket on the local no-model simulator."""

import argparse
import errno
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def run_simulator(command, agent, sim_env, home):
    with subprocess.Popen(command, env=sim_env, stdout=subprocess.PIPE, encoding="utf-8") as sim:
        try:
            listener = re.match(r"aa-sim listening on (http://127\.0\.0\.1:([1-9][0-9]{0,4}))(?=\s|$)",
                                sim.stdout.readline())
            if not listener or int(listener[2]) > 65535:
                raise SystemExit("Local simulator failed to start")
            url = listener[1]
            agent_env = dict(
                sim_env, HOME=home, TMPDIR=home, PYTHONNOUSERSITE="1",
                AA_PRACTICE_RECEIPTS="1", AA_API_URL=url, AA_USE_LLM="0", AA_LLM_BASE_URL=url + "/llm",
                OPENAI_BASE_URL=url + "/llm/v1", ANTHROPIC_BASE_URL=url + "/llm",
            )
            subprocess.run(agent, env=agent_env, check=True)
            try:
                if sim.wait(timeout=10):
                    raise SystemExit("Local simulator failed")
            except subprocess.TimeoutExpired:
                raise SystemExit("Agent exited before finishing the simulation") from None
        finally:
            if sim.poll() is None:
                sim.kill()


def require_new_path(out):
    if os.path.lexists(out):
        raise SystemExit(f"Output already exists. Choose a new directory with --out: {out}")


def check_files(results):
    files = {"result.json", "public_steps.jsonl", "run_trace.jsonl.gz", "fills.jsonl", "equity.jsonl"}
    if ({p.name for p in results.iterdir()} != files
            or any(p.is_symlink() or not p.is_file() for p in results.iterdir())):
        raise SystemExit("Incomplete practice output")


def check_results(results, season, label, spot):
    check_files(results)
    result = json.loads((results / "result.json").read_bytes())
    metrics = result["metrics"]
    steps = 6 if spot else 48
    complete = metrics["status"] == "finished" and metrics["steps_completed"] == steps
    # Preserve a valid liquidation report for a participant's custom main.py.
    liquidation = (not spot and metrics["status"] == "liquidated"
                   and 0 < metrics["steps_completed"] <= steps)
    if (result["season_id"] != season or result["mode"] != "practice"
            or not (complete or liquidation) or metrics["total_steps"] != steps
            or metrics["scoring_version"] != "v2" or result["diagnostics"]["model"]["requests"] != 0
            or result["est_llm_cost_usd_micros"] != 0):
        raise SystemExit(f"Unexpected {label} result")
    counts = {"public_steps.jsonl": metrics["steps_completed"],
              "equity.jsonl": metrics["steps_completed"] + 1, "fills.jsonl": metrics["total_fills"]}
    for name, expected in counts.items():
        count = 0
        with (results / name).open(encoding="utf-8") as lines:
            for line in lines:
                row = json.loads(line)
                if name != "fills.jsonl" and row["step_index"] != count:
                    raise SystemExit(f"Unexpected step in {name}")
                if name == "public_steps.jsonl" and row["llm_calls"] != 0:
                    raise SystemExit("Unexpected model calls")
                count += 1
        if count != expected:
            raise SystemExit(f"Incomplete {name}")
    return metrics


def rename_exclusive(ready, out):
    # Windows rename already refuses existing destinations. POSIX rename can
    # replace an empty directory, so require an exclusive kernel operation.
    if os.name == "nt":
        os.rename(ready, out)
        return
    import ctypes

    libc = ctypes.CDLL(None, use_errno=True)
    source, target = os.fsencode(ready), os.fsencode(out)
    if sys.platform == "darwin":
        rename = libc.renamex_np
        rename.argtypes = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint)
        status = rename(source, target, 4)  # RENAME_EXCL
    elif sys.platform == "linux":
        cwd = -100  # AT_FDCWD
        rename = libc.renameat2
        rename.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
        status = rename(cwd, source, cwd, target, 1)  # RENAME_NOREPLACE
    else:
        raise OSError(errno.ENOTSUP, os.strerror(errno.ENOTSUP))
    if status:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), out)


def save_results(results, out, season, label, spot):
    # Validate the staged copy on the destination filesystem before exposing it.
    check_files(results)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".aa-practice-") as stage:
        ready = Path(stage) / "ready"
        shutil.copytree(results, ready, symlinks=True)
        metrics = check_results(ready, season, label, spot)
        try:
            rename_exclusive(ready, out)
        except (ImportError, AttributeError, OSError) as exc:
            require_new_path(out)
            raise SystemExit(f"Cannot save {out} atomically ({exc}). Retry with --out on a local "
                             "filesystem supporting exclusive rename.") from None
        return metrics


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--spot-pair", action="store_true", help="run the six-step BTC spot/perpetual example")
    modes.add_argument("--spot-basket", action="store_true", help="run the six-step atomic pair basket")
    parser.add_argument("--out", type=Path, help="results directory (default out, out-spot-pair or out-spot-basket)")
    args = parser.parse_args()
    spot = args.spot_pair or args.spot_basket
    simulator = Path("bin/aa-sim.exe" if os.name == "nt" else "bin/aa-sim").absolute()
    # Never forward credentials, user Python settings or upstream endpoints to any child.
    sim_env = {"NO_PROXY": "*"}
    if os.name == "nt":
        sim_env["SystemRoot"] = os.environ["SystemRoot"]
    if args.spot_basket:
        generator, example = "spot-basket", "examples/spot_basket.py"
        season, label = "spot-basket-practice", "Spot basket"
    elif args.spot_pair:
        generator, example = "spot-practice", "examples/spot_pair.py"
        season, label = "spot-pair-practice", "BTC pair"
    else:
        generator, example = None, "main.py"
        bundle = "practice-season-1"
        season, label = bundle.removeprefix("practice-"), "Historical"
    out = args.out or Path("out-" + season.removesuffix("-practice") if spot else "out")
    require_new_path(out)
    if not Path(example).is_file():
        raise SystemExit(f"Missing {example} in the Starter directory")
    with tempfile.TemporaryDirectory(prefix="aa-starter-") as work:
        results = Path(work) / "results"
        if spot:
            bundle = Path(work) / "bundle"
            subprocess.run([simulator, generator, "--out", bundle], env=sim_env,
                           stdout=subprocess.DEVNULL, check=True)
            agent = [sys.executable, "-IB", example]
        else:
            entry = "aa-agent.exe" if os.name == "nt" else "aa-agent"
            agent = [Path(sys.executable).with_name(entry)]
        command = [simulator, "serve", "--bundle", bundle, "--out", results,
                   "--listen", "127.0.0.1:0", "--no-llm"]
        # Keep the simulator's private traces out of the agent's working and temp directories.
        with tempfile.TemporaryDirectory(prefix="aa-agent-") as home:
            run_simulator(command, agent, sim_env, home)
        metrics = save_results(results, out, season, label, spot)
        print(f"{label} results in {out}")
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
