# lutuw

I wrote lutuw after the third time chain loop in TLS certificates broke a release; it is one Python file.

lutuw - chain loop for TLS certificates, in Python


## Documentation

- [Usage guide](./USAGE.md): commands, flags and exit codes
- [Design notes](./DESIGN.md): scope and the decisions behind the output format
- [FAQ](./FAQ.md): common questions about chain loop
- [Changelog](./CHANGELOG.md): what changed in each release
- [Examples](./EXAMPLES.md): sample inputs and the reports they produce
- [Releases](https://github.com/gomyx/lutuw/releases) and [wiki](https://github.com/gomyx/lutuw/wiki)

## Motivation

Background. Public certificate lifetimes are capped and keep getting shorter. On top of that, PEM bundles can hold certificates in any order, but servers expect leaf first.

## Running it

```sh
python -m lutuw sample.tls
```

From code:

```python
from main import run

code = run(["--write", "sample.tls"])
raise SystemExit(code)
```

Exit codes: 0 clean, 1 findings, 2 unreadable input.

## What it catches

- Intermediate certificates must be sent by the server; clients rarely fetch them.
- Clock skew on a client makes a fresh certificate look not-yet-valid.
- The subject CN is ignored by modern clients when a SAN extension is present.

## Getting it

```sh
pip install git+https://github.com/gomyx/lutuw
```

Single file, standard library only. Works on Python 3.10 or newer.

## Flags

| Option | Effect |
|---|---|
| `--format ndjson` | one JSON object per finding |
| `--limit N` | inspect at most N certificates |
| `--fail-fast` | stop at the first finding |
| `--silent` | suppress output; rely on the exit code |

## Known gaps

Malformed certificates are flagged, not repaired.

## Helping out

If it mis-reports something, attach the input; that is all I need.

## Notes on TLS certificates

Public certificate lifetimes are capped and keep getting shorter. PEM bundles can hold certificates in any order, but servers expect leaf first. Intermediate certificates must be sent by the server; clients rarely fetch them. Clock skew on a client makes a fresh certificate look not-yet-valid. The subject CN is ignored by modern clients when a SAN extension is present. Wildcards cover exactly one label, not sub-subdomains.

## Sample output

```
lutuw [pass] certificate #1: public certificate lifetimes are capped and keep getting sho
lutuw [repair] certificate #2: PEM bundles can hold certificates in any order, but servers 
lutuw [repair] certificate #3: intermediate certificates must be sent by the server; client
lutuw [note] certificate #4: clock skew on a client makes a fresh certificate look not-ye
lutuw [pass] certificate #5: the subject CN is ignored by modern clients when a SAN exten
lutuw [pass] certificate #6: wildcards cover exactly one label, not sub-subdomains
lutuw [note] certificate #7: public certificate lifetimes are capped and keep getting sho
lutuw [pass] certificate #8: PEM bundles can hold certificates in any order, but servers 
lutuw [repair] certificate #9: intermediate certificates must be sent by the server; client
```

## Tests

Each rule has a fixture under tests/ and an expected report; the runner diffs them exactly. A fixed bug gets a new fixture.

## Choices made

Findings go to stdout, diagnostics to stderr. Strict by default, with flags to loosen. Output is ordered and reproducible.

## History

- v0.1.0: initial tagged release.
