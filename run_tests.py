"""Run every test: 5 network conditions x 2 protocols x 3 repeats.

Start with:  sudo .venv/bin/python run_tests.py
It needs sudo because tc changes the network. If it stops halfway, start it again:
finished runs are kept and skipped.
"""
import argparse
import os
import signal
import subprocess
import sys
import time

CONDITIONS = {  # test number: settings for tc netem
    1: "",
    2: "delay 50ms",
    3: "delay 200ms",
    4: "loss 5%",
    5: "delay 50ms loss 10%",
}
DRAIN_S = 10  # keep receiving this long after the vans finish, so late messages count

parser = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument("--duration", type=int, default=60, help="seconds per run")
parser.add_argument("--repeats", type=int, default=3)
parser.add_argument("--tests", type=int, nargs="+", choices=CONDITIONS, default=list(CONDITIONS))
parser.add_argument("--data", default="data/raw", help="folder for the CSV files and logs")
args = parser.parse_args()

HERE = os.path.dirname(os.path.abspath(__file__))
ENV = {**os.environ, "PYTHONUNBUFFERED": "1"}  # so messages reach the log immediately
running = []  # background programs we must stop at the end


def reset_network():
    # Fails harmlessly when there is nothing to reset.
    subprocess.run(["tc", "qdisc", "del", "dev", "lo", "root"], stderr=subprocess.DEVNULL)


def set_network(netem):
    reset_network()
    if netem:
        subprocess.run(["tc", "qdisc", "replace", "dev", "lo", "root", "netem", *netem.split()],
                       check=True)


def start(command, log_path, ready_text):
    """Start a program in the background and wait until its log shows it is ready."""
    with open(log_path, "w") as log:
        process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, cwd=HERE, env=ENV)
    running.append(process)
    for _ in range(300):  # up to 30 seconds
        with open(log_path) as log:
            if ready_text in log.read():
                return process
        if process.poll() is not None:
            break
        time.sleep(0.1)
    sys.exit(f"{command[0]} did not start. See {log_path}")


def stop(process):
    if process.poll() is None:
        process.send_signal(signal.SIGINT)  # same as Ctrl+C, so it saves its CSV
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
    running.remove(process)


def run_once(protocol, test, repeat):
    base = os.path.join(os.path.abspath(args.data), f"{protocol}_test{test}_run{repeat}")
    if os.path.exists(base + "_sent.csv") and os.path.exists(base + "_received.csv"):
        print("  already done, skipped")
        return

    set_network(CONDITIONS[test])
    broker = None
    if protocol == "mqtt":  # a fresh broker each time, so nothing is left from the last run
        broker = start(["mosquitto", "-c", "mosquitto.conf"], base + "_broker.log", "running")
    receiver = start([sys.executable, f"server_{protocol}.py", "--out", base + "_received.tmp"],
                     base + "_receiver.log", "saving to")

    with open(base + "_vans.log", "w") as log:
        vans = subprocess.run([sys.executable, f"van_{protocol}.py", "--out", base + "_sent.tmp",
                               "--duration", str(args.duration)],
                              stdout=log, stderr=subprocess.STDOUT, cwd=HERE, env=ENV)
    if vans.returncode != 0:
        sys.exit(f"The vans failed. See {base}_vans.log")

    time.sleep(DRAIN_S)
    stop(receiver)
    if broker:
        stop(broker)
    with open(base + "_receiver.log") as log:
        last_line = log.read().splitlines()[-1]
    if not last_line.startswith("Received"):  # it was killed before saving its last rows
        sys.exit(f"The receiver did not close properly. See {base}_receiver.log")
    # Only a complete run gets its final name, so a broken run is never analysed.
    os.replace(base + "_received.tmp", base + "_received.csv")
    os.replace(base + "_sent.tmp", base + "_sent.csv")
    print("  " + last_line)


if os.geteuid() != 0:
    sys.exit("Please start with: sudo .venv/bin/python run_tests.py")
# Some shells tell background programs to ignore Ctrl+C. The receivers need it, so switch it on.
signal.signal(signal.SIGINT, signal.default_int_handler)
os.makedirs(args.data, exist_ok=True)

# One full round of everything, then the next round. If the computer is busy for a few
# minutes, that affects one repeat of several tests and not all repeats of one test.
plan = [(p, t, r) for r in range(1, args.repeats + 1) for t in args.tests for p in ("udp", "mqtt")]
print(f"{len(plan)} runs, about {len(plan) * (args.duration + DRAIN_S + 5) / 60:.0f} minutes")
try:
    for i, (protocol, test, repeat) in enumerate(plan, 1):
        print(f"[{i}/{len(plan)}] {protocol} test {test} ({CONDITIONS[test] or 'normal'}), "
              f"run {repeat}", flush=True)
        run_once(protocol, test, repeat)
    print("All runs finished. Next: python analyze.py")
except KeyboardInterrupt:
    print("\nStopped. Start again to continue with the remaining runs.")
finally:
    for process in list(running):
        stop(process)
    reset_network()
    print("Network reset to normal.")
