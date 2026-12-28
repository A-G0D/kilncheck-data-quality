# Run evidence

## Manual review of the synthetic events

The demo represents a bad prediction export and an illustrative corrected
copy. The replacement values were supplied for this example. In practice,
recover them from the producing system or quarantine the rows. The engine
does not guess a correction or delete data.

| Data row | Evidence | Manual change |
|---|---|---|
| 3 | Same ID as row 2, score above 1, north clock behind row 1 | 102 to 103, 1.4 to 0.14, 09:59 to 10:59 UTC |
| 4 | Unknown site and empty score | east to north and blank to 0.60 |
| 5 | Text in a numeric field | ok to 0.88 |

[Before](before.json) has six findings across three of five records.
[After](after.json) passes five records using the identical contract digest.
The evidence tests compare serialized CLI-style reports and verify exactly
which six cells changed. The browser test exercises this edit, rerun and
download sequence and compares both exported reports.

## Baseline and held-out runs

[Benchmark JSON](benchmark.json) contains machine details, seeds, sizes,
input and contract digests, ordered finding digests, sample reports and
raw timings. The fixed validation contract predates the runs. The held-out
set uses a separate seed, JSONL framing and additional missing/extra fields.
This checks exact implementation agreement on a controlled workload.
It does not measure predictive accuracy or generalize to arbitrary data.

| Input | Rows | Flagged | Violations | Batch seconds / peak KiB | Stream A seconds / peak KiB | Stream B seconds / peak KiB |
|---|---:|---:|---:|---:|---:|---:|
| Wine, original | 1,599 | 240 | 240 | 0.021 / 16,512 | 0.049 / 14,080 | 0.060 / 14,080 |
| Development CSV | 10,000 | 742 | 757 | 0.089 / 18,548 | 0.218 / 14,208 | 0.198 / 14,208 |
| Scale CSV | 1,000,000 | 74,517 | 76,603 | 7.381 / 518,876 | 18.515 / 18,688 | 21.320 / 18,688 |
| Held-out JSONL | 50,000 | 5,108 | 5,293 | 0.632 / 50,520 | 1.244 / 15,104 | 1.444 / 15,104 |

The wine contract treats all 12 normalized columns as one candidate key.
For example, data row 5 repeats row 1. The 240 later occurrences merit
review. Repeated observations can be legitimate. The original file is
unchanged and no ground-truth error labels are implied.

The generator injects overlapping ID, site, score and time defects into
two site streams. The batch oracle materializes the file, uses Python
dictionaries, exact decimals and strptime, and implements just the two
benchmark contracts for the fixture and generated vocabulary. It shares no
production parser or validation functions. Both methods write ordered JSON
tuples of row, code, field and prior row. The harness compares their full
bytes, including order, and requires identical full streaming reports across
two runs. Human guidance text is outside the oracle comparison.

Every measured pass runs in a new process. Wall time uses perf_counter
from before file processing through closing the findings file. This includes
index work and writing findings, excluding interpreter startup, input
generation, outer comparisons and final summary serialization. Peak RSS is
Linux ru_maxrss for the process, including the interpreter. Filesystem cache,
temporary disk and total system memory are outside that metric. The batch
run comes first and cache state is uncontrolled. These are observations from
one cloud environment, not service guarantees. Reruns compare deterministic
results separately from timing, RSS and machine details.
