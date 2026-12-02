# Relate vs NetworkX benchmarks

Benchmarks comparing [Relate](https://github.com/relatedb/relate) 1.5.0 (an embedded, Cypher-speaking graph database written in Rust) with [NetworkX](https://networkx.org) 3.3 on the same random directed multigraph.

Everything here ran on one Apple arm64 laptop (64 GB RAM) with Python 3.12.7. Treat the numbers as a single-machine snapshot, not a general result.

## Recommendation: which one to use

**Use NetworkX when:**

- The graph fits in RAM and you build it once per job, then analyze it. Rebuilding from Parquet takes about 1.2 s at 400k edges and 15 s at 4M, and you only pay that once.
- You need graph algorithms (PageRank, centrality, community detection, shortest weighted paths). Relate has no algorithm library, only Cypher path queries.
- Your workflow is notebooks or batch pipelines reading from Delta or Parquet, and nothing needs to persist between runs.
- You mostly read and rarely write. NetworkX warm lookups are about 35x faster than Relate's per query (0.0006 ms vs 0.020 ms), though both are far below anything a person would notice.

**Use Relate when:**

- The graph changes in small durable updates. A single edge write costs 0.3 ms in Relate. In NetworkX the add is nearly free, but making it durable means re-saving the whole graph, which costs about 300 ms at 100k edges.
- The store persists between runs, and you reopen it rather than rebuild it. Reopen is about 4x faster than rebuilding NetworkX from Parquet: 0.31 s vs 1.20 s at 400k edges, 3.5 s vs 14.7 s at 4M.
- Agents or tools call the graph per query. A Relate CLI call costs about 263 ms, including process startup. A fresh NetworkX process that loads a pickle costs about 657 ms.
- You want Cypher as the interface, either for agents writing queries or for compatibility with Neo4j tools over Bolt or MCP.

**Do not use Relate when:**

- You rebuild the graph from source on every run. Relate's build path is slower than NetworkX's: 8 s vs 1.2 s at 400k edges, 97 s vs 15 s at 4M (LOAD CSV is no faster).
- The graph must fit in RAM. Both engines held about 5 to 6 GB at 4M edges, and Relate has no spill-to-disk.
- You need multiple concurrent writers. Relate stores are single-process.
- You need large result sets in one query. At 4M rows the default 256 MB expression memory limit stopped a full scan, and the 1M run required `RELATE_EXPRESSION_MEMORY_LIMIT=8gib`. Paginate instead when you can.

**Combined pattern:** keep the durable graph in Relate and run NetworkX on query results when you need algorithms. If Delta is the source of truth, the simpler design is usually to load from Delta into NetworkX per job. Only add a Relate store if you can update it incrementally rather than rebuilding it.

For sandboxed agents that load from Delta, see the section below.

## Running in an agent sandbox with Delta source data

Scenario: an agent runs in a sandbox, loads tables from Delta, and runs graph operations on them.

**Recommendation for this pattern: NetworkX fits better.** Relate is the better choice only if one of these holds:

- The sandbox keeps state across sessions on a persistent volume, so the store is reopened rather than rebuilt.
- The store is synced from Delta incrementally (for example with Delta change data feed) instead of rebuilt.
- Agents query with Cypher, or the graph is exposed over MCP with `relate serve --mcp`.
- Writes are small and frequent. The single-edge write costs in the Recommendation section apply here.

Why NetworkX fits the load-then-compute pattern:

- You pay the load cost once per job. Rebuilding from Parquet is quick at the sizes measured above.
- Both backends pay the same Delta read cost, so the Delta read can dominate and shrink the gap.
- Sandboxes are often ephemeral. If the store is not persisted, Relate has to rebuild from Delta, and its build path is about 7 times slower than NetworkX's (see the rebuild numbers above).
- NetworkX has graph algorithms (PageRank, centrality, community detection). Relate has Cypher path queries but no algorithm library.
- NetworkX is pure Python. Relate is a native binary.

Operational notes for Relate in a sandbox:

- Telemetry is on by default. Turn it off in the sandbox image with `relate telemetry off`.
- Each store is single-process. That works for one agent, but several agents cannot share one store.
- The whole graph must fit in memory, as noted above.
- Full-result queries can hit the expression memory limit described above. Raise it as described there, or paginate.
- Pin the version with `relate-db==1.5.0`. If your package index only has an older version, install the wheel from the [v1.5.0 release](https://github.com/relatedb/relate/releases/tag/v1.5.0).

Before choosing, measure these in your environment:

- The Delta read time for your tables, since it is shared by both backends.
- Graph size against the sandbox memory limit.
- Whether the agent writes back to the graph.
- Whether sessions are one-shot or repeated.

These benchmarks did not measure Delta reads.

For graphs that do not fit in sandbox memory, distributed graph processing on a Spark cluster (Spark GraphFrames) is likely a better fit than either option in a sandbox.

## Results

All times are in seconds unless noted. Numbers are medians where the item says so.

### Sweep: full run on the same random graph (relate-db 1.5.0)

| Size (nodes / edges) | Backend | Build | Full edge scan | 2-hop query (ms, mean) | Reopen or reload | Save | On-disk | Peak RSS |
|---|---|---|---|---|---|---|---|---|
| 10k / 40k | Relate | 0.72 | 0.11 | 0.039 | 0.037 | n/a | 0.74 MB | 157 MB |
| 10k / 40k | NetworkX | 0.069 | 0.028 | 0.0022 | 0.012 | 0.019 | 1.28 MB | 177 MB |
| 100k / 400k | Relate | 8.01 | 1.26 | 0.038 | 0.275 | n/a | 7.9 MB | 713 MB |
| 100k / 400k | NetworkX | 1.19 | 0.19 | 0.0047 | 0.184 | 0.325 | 13.6 MB | 771 MB |
| 1M / 4M | Relate | 93.2 | 15.7 | 0.051 | 3.62 | n/a | 82 MB | 5,455 MB |
| 1M / 4M | NetworkX | 14.6 | 1.93 | 0.0044 | 2.00 | 3.27 | 148 MB | 6,201 MB |

Build: Relate builds with Cypher `UNWIND` batches (`MATCH` plus `CREATE` per edge). NetworkX builds from a DataFrame that's already in memory. Relate's 1M full scan needs `RELATE_EXPRESSION_MEMORY_LIMIT=8gib`.

![Build and full scan time](images/sweep-build-and-scan.png)

Takeaway: NetworkX builds and scans this graph roughly 4 to 10 times faster than Relate at every size. The y-axis is logarithmic, so equal bar ratios are equal steps.

### Items 1 to 4 (relate-db 1.5.0)

**1. Reload from source.** Each measurement runs in a fresh process, median of 3. Relate opens the existing store. NetworkX reads the Parquet edges and rebuilds the graph.

| Size | Relate reopen | NetworkX rebuild from Parquet |
|---|---|---|
| 100k / 400k | 0.306 | 1.202 |
| 1M / 4M | 3.467 | 14.664 |

![Relate reopen vs NetworkX rebuild from Parquet](images/reload-vs-rebuild.png)

Takeaway: reopening an existing Relate store is about 4 times faster than rebuilding NetworkX from Parquet at both sizes.

**2. Build from the same source.** Relate UNWIND reads Parquet in Python. Relate LOAD CSV reads CSV files through the CLI, chunked at 300k rows because of LOAD CSV's ~8 MiB local byte cap. NetworkX reads Parquet. Median of 3 at 100k, one run at 1M.

| Size | Relate UNWIND | Relate LOAD CSV | NetworkX from Parquet |
|---|---|---|---|
| 100k / 400k | 8.387 | 6.582 | 1.175 |
| 1M / 4M | 97.10 | 115.00 | 14.98 |

![Build from the same source data](images/same-source-build.png)

Takeaway: when both start from the same file, NetworkX builds about 6 to 7 times faster than Relate UNWIND, and LOAD CSV does not close the gap at 1M (single run).

**3. Incremental writes.** Median of 3 trials on the 100k store. Relate adds each batch with WAL durability. NetworkX adds the batch in memory, then re-saves the whole graph with pickle.

| Batch | Relate add | NetworkX add | NetworkX pickle re-save |
|---|---|---|---|
| 1k edges | 0.0233 | 0.0023 | 0.2986 |
| 10k edges | 0.1795 | 0.0234 | 0.3162 |
| 100k edges | 1.9907 | 0.2273 | 0.4206 |

![Incremental writes](images/incremental-writes.png)

Takeaway: Relate is cheaper for small durable updates (1k and 10k edge batches, and especially single edges) because NetworkX has to re-save the whole graph. At 100k-edge batches NetworkX is cheaper. The NetworkX bar is the add median plus the pickle re-save median.

Single-edge writes (one autocommit statement per edge, 200 samples for Relate):

| Operation | Median | p95 |
|---|---|---|
| Relate single-edge write | 0.298 ms | 0.735 ms |
| NetworkX `add_edge` only | 0.0016 ms | n/a |
| NetworkX `add_edge` plus pickle re-save | 303.8 ms | n/a (10 samples) |

**4. Per-call cost for a point query.** Query: one-hop count from node 12345 on the 100k store. Fresh-process rows are medians of 10 wall-clock runs. Warm rows are means over 1,000 random start nodes.

| Call pattern | Time |
|---|---|
| Python interpreter start only (baseline) | 30 ms |
| Relate CLI, fresh process | 263 ms |
| Relate Python, fresh process (includes `import relate`) | 542 ms |
| NetworkX from pickle, fresh process (includes unpickling) | 657 ms |
| Relate, warm in-process | 0.020 ms |
| NetworkX, warm in-process | 0.00056 ms |

![Per-call cost from a fresh process](images/agent-per-call.png)

Takeaway: a one-off Relate CLI call is about 2.5 times faster than starting a fresh NetworkX process and unpickling. The warm in-process rows are sub-millisecond and on a different scale, so they appear in the table only.

## Caveats

- One machine, one random graph (uniform degrees, no hubs), and a single run for the 1M build item. Real graphs with hub nodes will change traversal costs.
- The sweep runs used one run per cell with no warm-up, so differences under about 2x are noise. Sub-millisecond 2-hop timings differed by up to 37% between the 1.4.0 and 1.5.0 sweeps.
- Parquet on local disk stands in for Delta. No Delta or network read was measured, so a real Delta source will change the reload and build numbers for both.
- NetworkX builds in the sweep start from a DataFrame already in memory. Item 2 is the fair build comparison, since both backends start from the same file.
- Relate's CLI has telemetry on by default. The benchmark subprocesses ran with `RELATE_TELEMETRY=off`. Run `relate telemetry off` to change your own setting.
- Peak RSS includes the numpy and pandas imports and the generated edge data in each process.

## Files

- `bench.py` runs the sweep for one backend and size. It prints a `RESULT` line with timings, memory, and store size.
- `bench_extra.py` runs items 1 to 4 (`--item prep|reload|build|incr|agent`). Each measurement that needs a fresh interpreter runs in its own subprocess.
- `make_charts.py` regenerates the PNGs in `images/` from the files in `results/` (needs `matplotlib`).
- `results/sweep-relate-1.5.0.jsonl` has the sweep results, one JSON object per line.
- `results/extra-items-1-4-relate-1.5.0.jsonl` has the item 1 to 4 results.

## Reproducing

Install the dependencies:

```bash
pip install "relate-db==1.5.0" networkx pandas pyarrow numpy
```

`relate-db` 1.5.0 is not on the default PyPI proxy in every environment. If your index only has 1.4.0, install the 1.5.0 wheel from the [v1.5.0 release](https://github.com/relatedb/relate/releases/tag/v1.5.0).

Items 2 and 4 call the Relate CLI. Download the 1.5.0 binary for your platform from the same release, then point the scripts at it:

```bash
export RELATE_CLI=/path/to/relate
```

Run the sweep, using the expression limit for the 1M size:

```bash
python bench.py --backend relate --n 10000 --m 40000
python bench.py --backend networkx --n 10000 --m 40000
RELATE_EXPRESSION_MEMORY_LIMIT=8gib python bench.py --backend relate --n 1000000 --m 4000000
python bench.py --backend networkx --n 1000000 --m 4000000
```

Run the extra items in order. Each reads the stores and files that earlier steps create:

```bash
python bench_extra.py --item prep
python bench_extra.py --item reload
python bench_extra.py --item build
python bench_extra.py --item incr
python bench_extra.py --item agent
```

Both scripts write under `/tmp/relate_bench` by default. `reload`, `incr`, and `agent` need the stores and NetworkX pickles that `bench.py` writes, so run the sweep first.
