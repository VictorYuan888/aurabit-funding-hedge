"""Run main.py, the BTC pair or the multi-asset basket on the local no-model simulator."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def run_simulator(command, agent, sim_env, work):
    with subprocess.Popen(command, env=sim_env, stdout=subprocess.PIPE, text=True) as sim:
        try:
            listener = re.match(r"aa-sim listening on (http://127\.0\.0\.1:([1-9][0-9]{0,4}))(?=\s|$)",
                                sim.stdout.readline())
            if not listener or int(listener[2]) > 65535:
                raise SystemExit("Local simulator failed to start")
            url = listener[1]
            agent_env = dict(
                sim_env, HOME=work, TMPDIR=work, PYTHONNOUSERSITE="1",
                AA_API_URL=url, AA_USE_LLM="0", AA_LLM_BASE_URL=url + "/llm",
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


def main():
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
    with tempfile.TemporaryDirectory(prefix="aa-starter-") as work:
        if spot:
            if args.spot_basket:
                generator, example = "spot-basket", "examples/spot_basket.py"
                season, label = "spot-basket-practice", "Spot basket"
                out = args.out or Path("out-spot-basket")
            else:
                generator, example = "spot-practice", "examples/spot_pair.py"
                season, label = "spot-pair-practice", "BTC pair"
                out = args.out or Path("out-spot-pair")
            if os.path.lexists(out):
                raise SystemExit(f"Output already exists. Choose a new directory with --out: {out}")
            bundle = Path(work) / "bundle"
            results = Path(work) / "results"
            subprocess.run([simulator, generator, "--out", bundle], env=sim_env,
                           stdout=subprocess.DEVNULL, check=True)
            agent = [sys.executable, "-IB", example]
        else:
            bundle = "practice-season-1"
            results = args.out or Path("out")
            entry = "aa-agent.exe" if os.name == "nt" else "aa-agent"
            agent = [Path(sys.executable).with_name(entry)]
        command = [simulator, "serve", "--bundle", bundle, "--out", results,
                   "--listen", "127.0.0.1:0", "--no-llm"]
        run_simulator(command, agent, sim_env, work)
        result = json.loads((results / "result.json").read_bytes())
        metrics = result["metrics"]
        if spot:
            if (result["season_id"] != season or result["mode"] != "practice"
                    or metrics["status"] != "finished" or metrics["steps_completed"] != 6
                    or result["diagnostics"]["model"]["requests"] != 0):
                raise SystemExit(f"Unexpected {label} result")
            # Only expose a completed run. copytree also refuses a concurrent writer.
            shutil.copytree(results, out)
            print(f"{label} results in {out}")
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
