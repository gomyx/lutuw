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

lutuw reads a PEM bundle, the same file you would hand to a web server, and works out how its certificates link to each other. It needs no OpenSSL: a small DER reader in the file extracts the subject, issuer, validity dates and DNS names from each certificate.

## Getting it

```sh
pip install git+https://github.com/gomyx/lutuw
```

Single file, standard library only. Works on Python 3.10 or newer. Without installing, run the file from a checkout:

```sh
python3 src/main.py fullchain.pem
```

## Running it

```sh
python -m lutuw sample.tls
```

The input is a text file with one or more `-----BEGIN CERTIFICATE-----` blocks. Anything between the blocks is ignored. Certificates are numbered from 1 in file order. Here a bundle holds a leaf and its intermediate, the leaf first:

```sh
python3 src/main.py good.pem
```

```
lutuw [note] certificate #1: public certificate lifetimes are capped: 500 days is over 398
lutuw [note] certificate #1: wildcards cover exactly one label, not sub-subdomains: *.*.example.test
lutuw [pass] certificate #2: ok: Example Intermediate
```

The leaf in this example was issued for 500 days and lists `*.*.example.test` as a name, so it gets two findings. Each certificate has at least one line, and a certificate with no findings gets a single `pass` line. The exit status is 1.

Exit codes: 0 clean, 1 findings, 2 unreadable input. Unknown options, a bad `--limit` or `--format` value, and a certificate block that does not decode also give 2. A file with no certificate blocks prints nothing and exits 0.

## What it catches

| Label | Finding |
|---|---|
| `note` | the issuer chain loops back on itself instead of ending at a self-signed root |
| `repair` | a certificate whose issuer appears earlier in the bundle, so the order is not leaf first |
| `note` | a lone certificate whose issuer is not in the bundle: intermediate certificates must be sent by the server; clients rarely fetch them |
| `note` | the certificate is not yet valid, already expired, or became valid less than a day ago, since clock skew on a client makes a fresh certificate look not-yet-valid |
| `note` | a non-CA leaf with a lifetime over 398 days |
| `note` | a leaf with a subject CN and no SAN extension: the subject CN is ignored by modern clients when a SAN extension is present |
| `note` | a DNS name in the SAN where a wildcard is not a whole leftmost label, or has more than one `*` |

A certificate counts as a leaf for the lifetime and CN checks when no other certificate in the bundle names it as issuer and it is not self-signed. A root that you include on purpose is therefore never reported for either.

### Wrong order

Here the same chain is stored intermediate, leaf, root:

```sh
python3 src/main.py wrong.pem
```

```
lutuw [pass] certificate #1: ok: Example Intermediate
lutuw [repair] certificate #2: PEM bundles can hold certificates in any order, but servers expect leaf first: issuer is #1
lutuw [note] certificate #2: public certificate lifetimes are capped: 500 days is over 398
lutuw [note] certificate #2: wildcards cover exactly one label, not sub-subdomains: *.*.example.test
lutuw [pass] certificate #3: ok: Example Root
```

### A lone certificate

A single certificate whose issuer is missing from the bundle, with a CN but no SAN, and past its end date:

```sh
python3 src/main.py single.pem
```

```
lutuw [note] certificate #1: issuer 'Example Intermediate' is not in the bundle; intermediate certificates must be sent by the server
lutuw [note] certificate #1: expired on 2026-06-01
lutuw [note] certificate #1: the subject CN is ignored by modern clients when a SAN extension is present, and there is none
```

The expiry check uses the clock of the machine running lutuw, so the result for the same file changes over time.

## Flags

| Option | Effect |
|---|---|
| `--format ndjson` | one JSON object per finding |
| `--limit N` | inspect at most N certificates |
| `--fail-fast` | stop at the first finding |
| `--silent` | suppress output; rely on the exit code |
| `--write` | save a leaf-first copy as <input>.fixed |

A lone `-` reads the bundle from standard input.

### Writing a leaf-first copy

`--write` reorders the certificates so each one is followed by its issuer, starting from the leaf. It copies the original PEM blocks unchanged, one after another, and drops anything between them. The input file is never modified, and with `-` the result goes to standard output:

```sh
python3 src/main.py --write --silent wrong.pem
python3 src/main.py wrong.pem.fixed
```

```
lutuw [note] certificate #1: public certificate lifetimes are capped: 500 days is over 398
lutuw [note] certificate #1: wildcards cover exactly one label, not sub-subdomains: *.*.example.test
lutuw [pass] certificate #2: ok: Example Intermediate
lutuw [pass] certificate #3: ok: Example Root
```

The corrected bundle is leaf, intermediate, root, and the ordering finding is gone.

### JSON lines

```sh
python3 src/main.py --format ndjson --limit 1 wrong.pem
```

```
{"certificate": 1, "status": "pass", "note": "ok: Example Intermediate"}
```

`--limit` counts certificates, not lines, so one certificate with two findings still prints both. `--fail-fast` finishes the certificate that has the first finding and then stops.

## From code

```python
import sys
sys.path.insert(0, "src")
from main import run, parse_cert, pem_blocks

code = run(["--fail-fast", "sample.tls"])
raise SystemExit(code)

text = open("fullchain.pem").read()
for der in pem_blocks(text):
    print(parse_cert(der)["subject_cn"])
```

`parse_cert(der)` returns the subject and issuer (as DER bytes and as CN), the validity dates and the SAN DNS names. `run(argv)` returns the exit code and never calls `sys.exit`.

## In pipelines

Gate a deploy on a clean bundle and only print when it fails:

```sh
python3 src/main.py --silent /etc/ssl/site/fullchain.pem || python3 src/main.py /etc/ssl/site/fullchain.pem
```

Read a bundle from another process:

```sh
cat leaf.pem intermediate.pem | python3 src/main.py -
```

## Known gaps

Malformed certificates are flagged, not repaired. Only RFC 5280 style names with a common name are shown, and the DER reader handles the standard certificate layout rather than every encoding. Signatures are not verified, so lutuw cannot tell a forged issuer from a real one; links are matched by name only. Whether a certificate is a CA is inferred from the bundle, not read from its extensions.

## Troubleshooting

**`usage: lutuw FILE`.** No input was named. Give a path or `-`.

**`cannot read`.** The file is missing, not text, or contains a certificate block that does not decode.

**No output.** Either `--silent` is set or the file holds no PEM certificate blocks.

## Helping out

If it mis-reports something, attach the input; that is all I need.

## Notes on TLS certificates

Public certificate lifetimes are capped and keep getting shorter. PEM bundles can hold certificates in any order, but servers expect leaf first. Intermediate certificates must be sent by the server; clients rarely fetch them. Clock skew on a client makes a fresh certificate look not-yet-valid. The subject CN is ignored by modern clients when a SAN extension is present. Wildcards cover exactly one label, not sub-subdomains.

## Tests

The tests are doctests in `src/main.py`:

```sh
python3 -m doctest src/main.py
```

No output means every example passed.

## Choices made

Findings go to stdout, diagnostics to stderr. Strict by default, with flags to loosen. Output is ordered and reproducible.

## History

- v0.1.0: initial tagged release.
