#!/usr/bin/env python
"""Regenerate the README charts from the JSONL files in results/.

Usage: python make_charts.py

Reads results/sweep-relate-1.5.0.jsonl and results/extra-items-1-4-relate-1.5.0.jsonl
and writes PNGs into images/. No numbers are hard-coded here.
"""
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"
IMAGES = ROOT / "images"
SWEEP = "results/sweep-relate-1.5.0.jsonl"
EXTRA = "results/extra-items-1-4-relate-1.5.0.jsonl"
VERSION = "relate-db 1.5.0, networkx 3.3"

RELATE = "#1f5fa8"
NX = "#d9822b"
NX_LIGHT = "#f0c28f"
GREY = "#8a8a8a"
DPI = 150

plt.rcParams.update({
    "font.size": 11,
    "axes.titlesize": 12,
    "axes.labelsize": 11,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "axes.axisbelow": True,
    "grid.color": "#e3e3e3",
    "grid.linewidth": 0.8,
    "legend.frameon": False,
    "figure.facecolor": "white",
})


def load(name):
    with open(RESULTS / name) as f:
        return [json.loads(line) for line in f if line.strip()]


sweep = load("sweep-relate-1.5.0.jsonl")
extra = load("extra-items-1-4-relate-1.5.0.jsonl")


def pick(rows, **kw):
    hits = [r for r in rows if all(r.get(k) == v for k, v in kw.items())]
    if len(hits) != 1:
        raise ValueError(f"expected 1 row for {kw}, got {len(hits)}")
    return hits[0]


def size_label(m):
    n = m // 4
    short = {10_000: "10k", 100_000: "100k", 1_000_000: "1M"}[n]
    edges = {40_000: "40k", 400_000: "400k", 4_000_000: "4M"}[m]
    return f"{short} nodes / {edges} edges"


def fmt_s(v, decimals=None):
    """Label format matching the README tables."""
    if decimals is not None:
        return f"{v:.{decimals}f}"
    if v < 0.1:
        return f"{v:.3f}"
    if v < 10:
        return f"{v:.2f}"
    return f"{v:.1f}"


def caption(fig, text):
    fig.text(0.01, 0.01, text, fontsize=8.5, color="#555555", ha="left", va="bottom")


def save(fig, name):
    IMAGES.mkdir(exist_ok=True)
    fig.savefig(IMAGES / name, dpi=DPI, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("wrote", IMAGES / name)


def bar_labels(ax, bars, labels, pad=3):
    for b, lab in zip(bars, labels):
        ax.annotate(lab, (b.get_x() + b.get_width() / 2, b.get_height()),
                    xytext=(0, pad), textcoords="offset points",
                    ha="center", va="bottom", fontsize=9)


# ---------------------------------------------------------------- a. basic operations by graph size
def chart_sweep():
    sizes = [(10_000, 40_000), (100_000, 400_000), (1_000_000, 4_000_000)]
    rel = [pick(sweep, backend="relate", n=n, m=m) for n, m in sizes]
    nxr = [pick(sweep, backend="networkx", n=n, m=m) for n, m in sizes]
    xt = [size_label(m).replace(" nodes / ", " nodes\n") for _, m in sizes]
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.8))
    for ax, key, title in [
        (axes[0], "build_total_s", "Build time"),
        (axes[1], "full_scan_s", "Full edge scan time"),
    ]:
        w = 0.38
        xs = range(len(sizes))
        rv = [r[key] for r in rel]
        nv = [r[key] for r in nxr]
        b1 = ax.bar([x - w / 2 for x in xs], rv, w, color=RELATE, label="Relate 1.5.0")
        b2 = ax.bar([x + w / 2 for x in xs], nv, w, color=NX, label="NetworkX 3.3")
        bar_labels(ax, b1, [fmt_s(v) for v in rv])
        bar_labels(ax, b2, [fmt_s(v) for v in nv])
        ax.set_yscale("log")
        ax.set_ylim(top=max(rv + nv) * 4)
        ax.set_xticks(list(xs))
        ax.set_xticklabels(xt, fontsize=9.5)
        ax.set_ylabel("Seconds (log scale)")
        ax.set_title(title)
    axes[0].legend(loc="upper left")
    fig.suptitle("Build and full edge scan time by graph size (lower is better)",
                 fontsize=13, y=1.0)
    fig.tight_layout(rect=(0, 0.04, 1, 0.98))
    caption(fig, f"Source: {SWEEP}, {VERSION}. Single run per cell. Y-axis is logarithmic.")
    save(fig, "sweep-build-and-scan.png")


# ---------------------------------------------------------------- b. reopen vs rebuild
def chart_reload():
    sizes = [(100_000, 400_000), (1_000_000, 4_000_000)]
    rows = [pick(extra, item="1_reload", n=n, m=m) for n, m in sizes]
    fig, axes = plt.subplots(1, 2, figsize=(9, 4.6))
    for ax, row, (n, m) in zip(axes, rows, sizes):
        vals = [row["relate_reopen_median_s"], row["nx_rebuild_from_parquet_median_s"]]
        bars = ax.bar(["Relate\nreopen store", "NetworkX\nrebuild from Parquet"], vals,
                      color=[RELATE, NX], width=0.55)
        bar_labels(ax, bars, [fmt_s(v, 3) for v in vals])
        ax.set_ylim(0, max(vals) * 1.15)
        ax.set_ylabel("Seconds, median of 3 fresh processes")
        ax.set_title(size_label(m))
    fig.suptitle("Reopening a Relate store vs rebuilding NetworkX from Parquet (lower is better)",
                 fontsize=12.5, y=1.0)
    fig.tight_layout(rect=(0, 0.04, 1, 0.98))
    caption(fig, f"Source: {EXTRA} (reopen vs rebuild test), {VERSION}.")
    save(fig, "reload-vs-rebuild.png")


# ---------------------------------------------------------------- c. build from the same source
def chart_same_source():
    sizes = [(100_000, 400_000), (1_000_000, 4_000_000)]
    rows = [pick(extra, item="2_build_same_source", n=n, m=m) for n, m in sizes]
    fig, axes = plt.subplots(1, 2, figsize=(10, 4.8))
    labels = ["Relate\nUNWIND batches", "Relate\nLOAD CSV", "NetworkX\nfrom Parquet"]
    colors = [RELATE, "#6f9fd6", NX]
    for ax, row, (n, m) in zip(axes, rows, sizes):
        vals = [row["relate_unwind_median_s"], row["relate_load_csv_median_s"],
                row["nx_rebuild_from_parquet_median_s"]]
        dec = 3 if row["runs"] > 1 else 2
        bars = ax.bar(labels, vals, color=colors, width=0.6)
        bar_labels(ax, bars, [fmt_s(v, dec) for v in vals])
        ax.set_ylim(0, max(vals) * 1.15)
        runs = row["runs"]
        note = f"median of {runs}" if runs > 1 else "single run"
        ax.set_ylabel(f"Seconds ({note})")
        ax.set_title(f"{size_label(m)} ({note})")
    fig.suptitle("Building the graph from the same source data (lower is better)",
                 fontsize=13, y=1.0)
    fig.tight_layout(rect=(0, 0.04, 1, 0.98))
    caption(fig, f"Source: {EXTRA} (build from the same source test), {VERSION}. The 1M result is a single run, "
                 "so treat it as indicative.")
    save(fig, "same-source-build.png")


# ---------------------------------------------------------------- d. incremental writes
def chart_incremental():
    batches = [1_000, 10_000, 100_000]
    rows = [pick(extra, item="3_incremental_batch", batch_edges=b) for b in batches]
    single = pick(extra, item="3_single_edge_write")
    fig, (ax, ax2) = plt.subplots(1, 2, figsize=(11, 4.9),
                                  gridspec_kw={"width_ratios": [1.7, 1]})
    w = 0.36
    xs = range(len(batches))
    rv = [r["relate_add_median_s"] for r in rows]
    na = [r["nx_add_median_s"] for r in rows]
    ns = [r["nx_resave_pickle_median_s"] for r in rows]
    tot = [a + s for a, s in zip(na, ns)]
    b1 = ax.bar([x - w / 2 for x in xs], rv, w, color=RELATE, label="Relate add (WAL durable)")
    b2 = ax.bar([x + w / 2 for x in xs], ns, w, color=NX_LIGHT,
                label="NetworkX pickle re-save")
    b3 = ax.bar([x + w / 2 for x in xs], na, w, bottom=ns, color=NX,
                label="NetworkX add (in memory)")
    bar_labels(ax, b1, [fmt_s(v, 4) for v in rv])
    for x, t in zip(xs, tot):
        ax.annotate(f"{t:.2f} total", (x + w / 2, t), xytext=(0, 3),
                    textcoords="offset points", ha="center", va="bottom", fontsize=9)
    ax.set_ylim(0, max(rv + tot) * 1.15)
    ax.set_xticks(list(xs))
    ax.set_xticklabels([f"{b // 1000}k edges" for b in batches])
    ax.set_xlabel("Batch size added to the 100k-node / 400k-edge store")
    ax.set_ylabel("Seconds, median of 3 trials")
    ax.set_title("Durable batch writes")
    ax.legend(loc="upper left")

    vals = [single["relate_autocommit_median_ms"],
            single["nx_add_edge_plus_pickle_resave_median_ms"]]
    bars = ax2.bar(["Relate\nsingle write", "NetworkX add_edge\n+ pickle re-save"], vals,
                   color=[RELATE, NX], width=0.55)
    bar_labels(ax2, bars, [f"{vals[0]:.3f} ms", f"{vals[1]:.1f} ms"])
    ax2.set_yscale("log")
    ax2.set_ylim(0.1, max(vals) * 5)
    ax2.set_ylabel("Milliseconds per edge (log scale)")
    ax2.set_title("Single-edge durable write")
    fig.suptitle("Incremental writes: Relate vs NetworkX add plus re-save (lower is better)",
                 fontsize=13, y=1.0)
    fig.tight_layout(rect=(0, 0.07, 1, 0.98))
    caption(fig, f"Source: {EXTRA} (incremental writes test), {VERSION}. NetworkX bar height is the sum of the "
                 "add median and the pickle re-save median.\nRight panel y-axis is logarithmic; "
                 f"Relate single-edge median over {single['ops_relate']} samples, NetworkX over "
                 f"{single['nx_add_edge_plus_pickle_resave_samples']}.")
    save(fig, "incremental-writes.png")


# ---------------------------------------------------------------- e. per-call cost from a fresh process
def chart_agent():
    r = pick(extra, item="4_agent_per_call")
    items = [
        ("Python interpreter start only (baseline)", r["python_startup_median_ms"], GREY),
        ("Relate CLI, fresh process", r["relate_cli_median_ms"], RELATE),
        ("Relate Python, fresh process\n(includes import relate)",
         r["relate_python_fresh_process_median_ms"], RELATE),
        ("NetworkX from pickle, fresh process\n(includes unpickling)",
         r["networkx_pickle_fresh_process_median_ms"], NX),
    ]
    items = items[::-1]
    fig, ax = plt.subplots(figsize=(9.5, 4.3))
    bars = ax.barh([i[0] for i in items], [i[1] for i in items],
                   color=[i[2] for i in items], height=0.6)
    for b, i in zip(bars, items):
        ax.annotate(f"{i[1]:.0f} ms", (b.get_width(), b.get_y() + b.get_height() / 2),
                    xytext=(4, 0), textcoords="offset points", va="center", fontsize=10)
    ax.set_xlim(0, max(i[1] for i in items) * 1.15)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel(f"Milliseconds per call, median of {r['runs']} wall-clock runs")
    ax.set_title("Cost of one point query from a fresh process (lower is better)")
    from matplotlib.patches import Patch
    ax.legend(handles=[Patch(color=RELATE, label="Relate 1.5.0"),
                       Patch(color=NX, label="NetworkX 3.3"),
                       Patch(color=GREY, label="Baseline")],
              loc="upper right")
    fig.tight_layout(rect=(0, 0.1, 1, 1))
    caption(fig, f"Source: {EXTRA} (per-call cost test), {VERSION}. One-hop count query on the 100k-node store.\n"
                 f"Warm in-process calls ({r['relate_warm_inprocess_mean_ms']:.3f} ms Relate, "
                 f"{r['networkx_warm_inprocess_mean_ms']:.5f} ms NetworkX) are sub-millisecond "
                 "and are in the README table only.")
    save(fig, "agent-per-call.png")


if __name__ == "__main__":
    chart_sweep()
    chart_reload()
    chart_same_source()
    chart_incremental()
    chart_agent()
