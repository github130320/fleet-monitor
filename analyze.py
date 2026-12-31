"""Calculate the metrics for every test run and draw the graphs."""
import argparse
import glob
import os
import re

import matplotlib
matplotlib.use("Agg")  # draw to files, no window needed
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--data", default="data/raw")
parser.add_argument("--results", default="results")
args = parser.parse_args()

LABELS = {1: "Normal", 2: "50 ms\ndelay", 3: "200 ms\ndelay", 4: "5%\nloss", 5: "50 ms +\n10% loss"}
COLORS = {"udp": "#257de0", "mqtt": "#f47230"}
INK, MUTED, GRID = "#191919", "#666666", "#e4e4e4"


def load_run(sent_path):
    """Return all sent messages, with the latency in ms (empty if it never arrived)."""
    sent = pd.read_csv(sent_path)
    received = pd.read_csv(sent_path.replace("_sent.csv", "_received.csv"))
    # QoS 1 can deliver a message twice: keep only the first arrival.
    first = received.sort_values("recv_ns").drop_duplicates(["van_id", "seq"])
    run = sent.merge(first[["van_id", "seq", "recv_ns"]], on=["van_id", "seq"], how="left")
    # Subtract as whole numbers. As decimals, nanosecond times would lose precision.
    run["latency_ms"] = (run["recv_ns"].astype("Int64") - run["sent_ns"]).astype("Float64") / 1e6
    run["latency_ms"] = run["latency_ms"].astype(float)
    return run, len(received) - len(first)


def metrics(run, duplicates):
    arrived = run.dropna(subset=["latency_ms"]).sort_values(["van_id", "seq"])
    latency = arrived["latency_ms"]
    # Jitter: change in latency from one received message to the next, per van.
    change = arrived.groupby("van_id")["latency_ms"].diff().abs()
    duration_s = run["seq"].max() + 1  # one message per second
    return {
        "sent": len(run),
        "received": len(arrived),
        "duplicates": duplicates,
        "loss_pct": 100 * (1 - len(arrived) / len(run)),
        "median_ms": latency.median(),
        "p95_ms": latency.quantile(0.95),
        "max_ms": latency.max(),
        "jitter_ms": change.mean(),
        # Vans report every second, so after 1 s a newer update should be there already.
        "within_1s_pct": 100 * (latency <= 1000).sum() / len(run),
        "throughput_Bps": arrived["bytes"].sum() / duration_s,
        "duration_s": duration_s,
    }


rows, runs = [], {}
for path in sorted(glob.glob(os.path.join(args.data, "*_sent.csv"))):
    protocol, test, repeat = re.search(r"(udp|mqtt)_test(\d+)_run(\d+)_sent", path).groups()
    run, duplicates = load_run(path)
    runs.setdefault((protocol, int(test)), []).append(run)
    rows.append({"test": int(test), "protocol": protocol, "run": int(repeat),
                 **metrics(run, duplicates)})
if not rows:
    raise SystemExit(f"No finished runs in {args.data}. Run run_tests.py first.")

per_run = pd.DataFrame(rows).sort_values(["test", "protocol", "run"])
if per_run["duration_s"].nunique() > 1:
    print("WARNING: the runs have different durations, so they are not comparable.")
if any((r["latency_ms"] < 0).any() for group in runs.values() for r in group):
    print("WARNING: some latencies are negative. The computer clock changed during a run.")

# One row per test and protocol: the middle value of the repeats.
summary = per_run.drop(columns=["run", "duration_s"]).groupby(["test", "protocol"]).median()
summary.insert(0, "runs", per_run.groupby(["test", "protocol"]).size())
# MQTT has an extra hop, so also compare each protocol with its own Test 1.
if 1 in per_run["test"].values:
    normal = summary["median_ms"].xs(1, level="test")
    summary["added_vs_test1_ms"] = summary["median_ms"] - summary.index.get_level_values(
        "protocol").map(normal)

os.makedirs(args.results, exist_ok=True)
per_run.round(3).to_csv(os.path.join(args.results, "per_run.csv"), index=False)
summary.round(3).to_csv(os.path.join(args.results, "summary.csv"))
print(summary.drop(columns=["sent", "duplicates"]).round(2).to_string())

plt.rcParams.update({"font.size": 10, "text.color": INK, "axes.labelcolor": MUTED,
                     "xtick.color": MUTED, "ytick.color": MUTED, "axes.edgecolor": GRID,
                     "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "axes.axisbelow": True, "grid.color": GRID,
                     "grid.linewidth": 0.8, "xtick.major.size": 0, "ytick.major.size": 0,
                     "ytick.minor.size": 0})
plain_numbers = matplotlib.ticker.FuncFormatter(lambda value, _: f"{value:,g}")

# Graph 1: every run is a dot, the short line is the middle value.
fig, axes = plt.subplots(2, 2, figsize=(10, 7.5))
panels = [("median_ms", "Median latency (ms, log scale)"),
          ("p95_ms", "95th percentile latency (ms, log scale)"),
          ("jitter_ms", "Jitter (ms, log scale)"),
          ("loss_pct", "Messages lost (%)")]
tests = sorted(per_run["test"].unique())
for ax, (column, title) in zip(axes.flat, panels):
    for protocol, shift in (("udp", -0.16), ("mqtt", 0.16)):
        for x, test in enumerate(tests):
            values = per_run.query("test == @test and protocol == @protocol")[column]
            if values.empty:
                continue
            ax.hlines(values.median(), x + shift - 0.12, x + shift + 0.12, INK, linewidth=1.5, zorder=2)
            ax.scatter([x + shift] * len(values), values, s=64, color=COLORS[protocol],
                       edgecolor="white", linewidth=1.5, zorder=3,
                       label=protocol.upper() if x == 0 else None)
    if column == "loss_pct":
        ax.set_ylim(-0.5, max(5, per_run[column].max() * 1.15))
    else:
        ax.set_yscale("log")
        ax.yaxis.set_major_formatter(plain_numbers)
    ax.set_title(title, loc="left", fontsize=11, color=INK)
    ax.set_xticks(range(len(tests)), [LABELS[t] for t in tests])
    ax.set_xlim(-0.5, len(tests) - 0.5)
    ax.grid(axis="x", visible=False)
handles, names = axes[0, 0].get_legend_handles_labels()
fig.suptitle("UDP and MQTT under five network conditions", x=0.02, ha="left",
             fontsize=14, fontweight="bold")
fig.legend(handles, names, loc="upper right", ncols=2, frameon=False)
fig.text(0.02, 0.01, "Each dot is one run; the line is the middle value. MQTT goes through a broker, "
         "so the network delay applies twice.", color=MUTED, fontsize=9)
fig.tight_layout(rect=(0, 0.03, 1, 0.97))
fig.savefig(os.path.join(args.results, "overview.png"), dpi=150)

# Graph 2: how many of the sent messages had arrived after a given time?
lossy = [t for t in (4, 5) if t in tests]
if lossy:
    fig, axes = plt.subplots(1, len(lossy), figsize=(5 * len(lossy), 4.4), sharey=True, squeeze=False)
    for ax, test in zip(axes.flat, lossy):
        for protocol in ("udp", "mqtt"):
            if (protocol, test) not in runs:
                continue
            latency = pd.concat(runs[protocol, test])["latency_ms"]
            arrived = np.sort(latency.dropna())
            share = 100 * np.arange(1, len(arrived) + 1) / len(latency)
            # Continue the line to the right edge: lost messages never arrive.
            ax.step(np.append(arrived, 20_000), np.append(share, share[-1]), where="post",
                    color=COLORS[protocol], linewidth=2, label=protocol.upper())
        ax.set_xscale("log")
        ax.set_xlim(0.1, 20_000)
        ax.set_ylim(0, 103)
        ax.xaxis.set_major_formatter(plain_numbers)
        ax.set_title(LABELS[test].replace("\n", " "), loc="left", fontsize=11, color=INK)
        ax.set_xlabel("Time since sending (ms, log scale)")
    axes[0, 0].set_ylabel("Sent messages that arrived (%)")
    axes[0, 0].legend(frameon=False, loc="lower right")
    fig.suptitle("How many messages have arrived, and when?", x=0.02, ha="left",
                 fontsize=14, fontweight="bold")
    fig.tight_layout()
    fig.savefig(os.path.join(args.results, "arrival_over_time.png"), dpi=150)

print(f"\nSaved tables and graphs in {args.results}/")
