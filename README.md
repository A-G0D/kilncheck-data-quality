# Kilncheck

**A streaming data quality gate for tabular ML inputs.** Draft a schema from a
sample, review the rules, then validate a single CSV or JSONL batch before it
enters training or scoring. The CLI and local browser editor use the same
deterministic Python engine. There is no learned model or cross-file matching.

Python 3.11+ with SQLite is sufficient to run from source. All commands here
start at the repository root. The optional install exposes the same commands
as `kilncheck` via the included pyproject. No network is needed to run the checks.

## Try a complete review

```sh
python3 -m kilncheck infer examples/reviewed.csv --sample 3 > draft.json
python3 -m kilncheck check examples/events.csv examples/events.json --issues issues.jsonl > before.json
# Expected exit 1. Inspect before.json and compare the key and time with the prior rows.
python3 -m kilncheck check examples/reviewed.csv examples/events.json > after.json
# Expected exit 0. The reviewed example keeps the same contract.
python3 -m kilncheck serve
```

Open http://127.0.0.1:8765/ on the same machine. The demo starts with six
violations on three records. Filter by rule, edit the input or import
`examples/reviewed.csv`, run checks again, and save the report, data or
contract. Import a different file and choose **Infer draft** to replace the
demo rules. Inference uses up to 1,000 records by default and only proposes
types and nullability. Inspect the draft before adding domain and key rules.
A bad value in a CSV sample can widen a numeric field to string.

The editor sends data to a single-user loopback server only. Keep it local.
It accepts up to 1 MiB each of input and contract, shows the first 100
findings and invalidates results on edit. Editing text normalizes line
endings to LF. Unedited imported data retains its bytes. The contract download
saves the draft as written, including any errors. Use the CLI for large files.

## Automate the decision

```sh
python3 -m kilncheck check examples/winequality-red.csv examples/wine.json --delimiter ';' --limit 3
```

An exit of **0** means pass, **1** means completed with violations,
and **2** means an input, rule, usage or I/O error. Interrupts exit 130.
Accept only exit 0. A successful scan emits one JSON report on stdout even
when violations occurred. Diagnostics go to stderr. Use a fresh report path
and check the exit code before consuming it. Shell redirection truncates a
file immediately, so keep output paths separate from inputs.

* `--format csv|jsonl` overrides the file extension. CSV supports comma,
  semicolon or a literal tab. `infer --sample N` accepts 1–10,000.
* `--limit N` retains 0–1,000 examples (default 25). Counts always cover the
  full scan. `--issues NEW.jsonl` streams every violation to a temporary file
  then creates the requested new path using a hard link on completion.
  Existing destinations are refused. Use a filesystem that supports links.
* Report fields include record and rejected-record totals, violations per
  rule, first examples, omitted count, engine version and input SHA-256.
  Contract SHA-256 uses compact, sorted, ASCII-escaped JSON. Row numbers
  start at one after the header, including records spanning multiple lines.
  Observations are clipped to 120 characters. JSON numbers are preserved as
  lexical text with a json_number marker. Duplicate previews show the
  canonical key. Reports contain values. Handle them as you would the input.

## Contract v1

```json
{
  "version": 1,
  "fields": {
    "id": {"type": "integer", "min": 1},
    "site": {"type": "string", "enum": ["north", "south"]},
    "score": {"type": "number", "min": 0, "max": 1},
    "at": {"type": "timestamp"}
  },
  "unique": ["id"],
  "order": {"field": "at", "by": ["site"]}
}
```

| Rule | Behavior |
|---|---|
| fields | Exact names, any column order. Missing and extra columns produce a finding per affected record. Empty string and JSON null count as null. Only explicit nullable true allows either. A missing column always fails. |
| type | string, integer, number, boolean or timestamp. JSON native types must match. CSV booleans are true or false in lowercase. Text is case sensitive and whitespace is preserved. |
| min, max | Inclusive numeric bounds. Supply integers or quote exact decimal bounds. Decimal comparisons avoid binary rounding. Numeric syntax follows JSON, up to 128 characters and stored decimal exponent within ±1000. Integer tokens cannot include a fraction or exponent. |
| enum | Nonempty list of distinct nonempty strings on a string field. |
| unique | Optional nonempty list forming a single composite key. Every later occurrence points to the first. Numerically equal values and equivalent UTC instants share keys. |
| order | Optional timestamp field with nondecreasing UTC time within each by tuple. Omit by for global order. Ties pass. A regression points to the earliest row at the maximum time seen so far. |

Use timestamps like `2025-04-02T12:45:21.123Z` with seconds, optional
1–6 fractional digits and Z or a signed HH:MM offset. Null or invalid
components skip the dependent key or time check. Unrelated errors do not
suppress valid key or time state. Findings are ordered by record, sorted
extra columns, sorted field names, uniqueness, then time. Unknown contract
keys fail closed.

Use UTF-8 with optional BOM and LF or CRLF. CSV follows Python's strict
reader with double quotes and a header. JSONL requires one nonempty flat
object per line. Blank records, malformed framing, duplicate names, nested
data, bad UTF-8, empty batches and invalid contracts stop the run. Limits
are 1 MiB per logical record including its newline and per contract, 256
columns, 128 printable characters per name and the Python CSV field limit
(normally 131,072 characters). Inference cannot resolve mixed JSON native
types. All-null columns default to nullable strings. Inference neither scans
past its sample nor fills missing columns.

## Resource tradeoffs and evidence

The compiler validates the grammar once, binds field parsers, prepares
decimal bounds and sets, and resolves the key and clock columns. The scan
keeps one record, bounded findings and a small SQLite page cache. Temporary
B-tree indexes require disk proportional to distinct keys and groups, with
logarithmic lookup cost. They use disposable transactions in the system
temporary directory. Leave space for indexes and optional findings.
An abrupt process kill can leave temporary files behind.

On the recorded Linux run, one million CSV rows required **18.25 MiB peak
RSS** and 18.52–21.32 seconds. The batch oracle used **506.71 MiB** and 7.38
seconds. See [measurements, review notes and limits](evidence/README.md).

```sh
python3 -m unittest discover -v
python3 -m tests.browser
python3 -m bench.run > rerun.json
python3 -m bench.verify rerun.json
```

The browser test needs separately installed Python Playwright and Chromium.
The benchmark requires Linux, enabled assertions, about 0.6 GiB of available
memory for the batch baseline and temporary disk space. Generation and
checking are offline. Verification compares all deterministic fields.

## License and authorship

OpenAI Codex (AI) wrote this project. Code and original materials use the
[MIT license](LICENSE). The unchanged red-wine fixture is CC BY 4.0.
Keep [NOTICE.md](NOTICE.md) for the full attribution, citation and hashes.
