"""lutuw: chain loop.

Reads a PEM bundle, follows issuer links between its certificates and reports
loops, wrong ordering, missing intermediates and common certificate traps.

>>> name = lambda cn: tlv(0x30, tlv(0x31, tlv(0x30, tlv(6, b"\\x55\\x04\\x03") + tlv(0x0c, cn.encode()))))
>>> val = tlv(0x30, tlv(0x17, b"240101000000Z") + tlv(0x17, b"250101000000Z"))
>>> tbs = tlv(0x30, tlv(2, b"\\x01") + tlv(0x30, b"") + name("Root") + val + name("Leaf") + tlv(0x30, b""))
>>> c = parse_cert(tlv(0x30, tbs))
>>> c["subject_cn"], c["issuer_cn"], c["not_before"].year, c["not_after"].year, c["san"]
('Leaf', 'Root', 2024, 2025, [])
>>> import base64
>>> pem = "-----BEGIN CERTIFICATE-----\\n" + base64.b64encode(b"abc").decode() + "\\n-----END CERTIFICATE-----"
>>> pem_blocks("x\\n" + pem + "\\n")
[b'abc']
>>> der_len(tlv(4, b"x" * 200))
(4, 3, 200)
>>> import datetime as dt
>>> d = dt.datetime(2025, 1, 1)
>>> mk = lambda s, i: {"subject": s, "issuer": i, "subject_cn": s.decode(), "issuer_cn": i.decode(), "san": ["a.test"], "not_before": d, "not_after": d + dt.timedelta(days=90)}
>>> analyse([mk(b"A", b"B"), mk(b"B", b"A")], dt.datetime(2025, 2, 1))[0][0][1]
'chain loops back to certificate #1 (A)'
>>> chain_order([mk(b"B", b"R"), mk(b"A", b"B")])
[1, 0]
>>> run([])
2
"""
import base64
import datetime as dt
import json
import re
import sys

VERSION = "0.3.6"
SAN_OID = b"\x55\x1d\x11"
CN_OID = b"\x55\x04\x03"


def tlv(tag, body):
    """Encode one DER element."""
    n = len(body)
    head = bytes([n]) if n < 128 else bytes([0x80 | (n.bit_length() + 7) // 8]) + n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([tag]) + head + body


def der_len(b, i=0):
    """Return (tag, header_length, content_length) of the element at b[i]."""
    n = b[i + 1]
    if n < 128:
        return b[i], 2, n
    k = n & 0x7F
    return b[i], 2 + k, int.from_bytes(b[i + 2:i + 2 + k], "big")


def items(b):
    """Split the content of a constructed element into (tag, content, full) triples."""
    out, i = [], 0
    while i < len(b):
        tag, h, n = der_len(b, i)
        out.append((tag, b[i + h:i + h + n], b[i:i + h + n]))
        i += h + n
    return out


def cn_of(name):
    for _, rdn, _ in items(name):
        for _, atv, _ in items(rdn):
            parts = items(atv)
            if parts and parts[0][1] == CN_OID:
                return parts[1][1].decode("utf-8", "replace")
    return ""


def when(t):
    s = t[1].decode()
    fmt = "%y%m%d%H%M%SZ" if t[0] == 0x17 else "%Y%m%d%H%M%SZ"
    return dt.datetime.strptime(s, fmt)


def parse_cert(der):
    """Extract subject, issuer, validity and SAN names from a DER certificate."""
    tbs = items(items(items(der)[0][1])[0][1])
    o = 1 if tbs[0][0] == 0xA0 else 0
    issuer, validity, subject = tbs[o + 2], items(tbs[o + 3][1]), tbs[o + 4]
    san = []
    for t, body, _ in tbs[o + 6:]:
        if t == 0xA3:
            for _, ext, _ in items(items(body)[0][1]):
                e = items(ext)
                if e[0][1] == SAN_OID:
                    san = [n[1].decode() for n in items(items(e[-1][1])[0][1]) if n[0] == 0x82]
    return {"subject": subject[2], "issuer": issuer[2], "subject_cn": cn_of(subject[1]), "issuer_cn": cn_of(issuer[1]),
            "not_before": when(validity[0]), "not_after": when(validity[1]), "san": san}


def pem_blocks(text):
    return [base64.b64decode("".join(m.split())) for m in
            re.findall(r"-----BEGIN CERTIFICATE-----(.*?)-----END CERTIFICATE-----", text, re.S)]


def analyse(certs, now):
    """Return, per certificate in bundle order, a list of (status, note) findings."""
    res = [[] for _ in certs]
    by_subject = {c["subject"]: i for i, c in enumerate(certs)}
    for i, c in enumerate(certs):
        j = by_subject.get(c["issuer"])
        selfsigned = c["subject"] == c["issuer"]
        seen, k = {i}, j
        while k is not None and certs[k]["subject"] != certs[k]["issuer"] and not selfsigned:
            if k in seen:
                res[i].append(("note", "chain loops back to certificate #%d (%s)" % (k + 1, certs[k]["subject_cn"])))
                break
            seen.add(k)
            k = by_subject.get(certs[k]["issuer"])
        if j is not None and j < i and not selfsigned:
            res[i].append(("repair", "PEM bundles can hold certificates in any order, but servers expect leaf first: issuer is #%d" % (j + 1)))
        if j is None and not selfsigned and len(certs) == 1:
            res[i].append(("note", "issuer %r is not in the bundle; intermediate certificates must be sent by the server" % c["issuer_cn"]))
        if now < c["not_before"]:
            res[i].append(("note", "not valid until %s" % c["not_before"].date()))
        elif now - c["not_before"] < dt.timedelta(days=1):
            res[i].append(("note", "valid for less than a day; clock skew on a client makes a fresh certificate look not-yet-valid"))
        if now > c["not_after"]:
            res[i].append(("note", "expired on %s" % c["not_after"].date()))
        issues = any(d["issuer"] == c["subject"] and d is not c for d in certs)
        days = (c["not_after"] - c["not_before"]).days
        if not issues and not selfsigned and days > 398:
            res[i].append(("note", "public certificate lifetimes are capped: %d days is over 398" % days))
        if c["subject_cn"] and not c["san"] and not issues and not selfsigned:
            res[i].append(("note", "the subject CN is ignored by modern clients when a SAN extension is present, and there is none"))
        for n in c["san"]:
            if "*" in n and not re.fullmatch(r"\*\.[^*.]+(\.[^*.]+)+", n):
                res[i].append(("note", "wildcards cover exactly one label, not sub-subdomains: " + n))
    return [r or [("pass", "ok: %s" % certs[i]["subject_cn"])] for i, r in enumerate(res)]


def chain_order(certs):
    """Return indexes ordered leaf first, following issuer links."""
    by_subject = {c["subject"]: i for i, c in enumerate(certs)}
    issuers = {c["issuer"] for c in certs if c["subject"] != c["issuer"]}
    order = []
    for start in [i for i, c in enumerate(certs) if c["subject"] not in issuers] + list(range(len(certs))):
        k = start
        while k is not None and k not in order:
            order.append(k)
            k = by_subject.get(certs[k]["issuer"]) if certs[k]["subject"] != certs[k]["issuer"] else None
    return order


def run(argv):
    """Check the inputs named in argv and return an exit code."""
    limit, fail_fast, stdin, silent, nd, write = None, False, False, False, False, False
    files, i = [], 0
    while i < len(argv):
        a = argv[i]
        if a == "--limit":
            i += 1
            if i >= len(argv) or not argv[i].isdigit() or int(argv[i]) < 1:
                print("lutuw: --limit needs a positive integer", file=sys.stderr)
                return 2
            limit = int(argv[i])
        elif a == "--fail-fast":
            fail_fast = True
        elif a == "--silent":
            silent = True
        elif a == "--write":
            write = True
        elif a == "-":
            stdin = True
        elif a == "--format":
            i += 1
            if i >= len(argv) or argv[i] != "ndjson":
                print("lutuw: --format only supports ndjson", file=sys.stderr)
                return 2
            nd = True
        elif a.startswith("--"):
            print("lutuw: unknown option " + a, file=sys.stderr)
            return 2
        else:
            files.append(a)
        i += 1
    if not files and not stdin:
        print("usage: lutuw FILE", file=sys.stderr)
        return 2
    try:
        text = sys.stdin.read() if stdin else open(files[0], encoding="utf-8").read()
        certs = [parse_cert(d) for d in pem_blocks(text)]
    except (OSError, UnicodeDecodeError, ValueError, IndexError):
        print("lutuw: cannot read " + ("stdin" if stdin else files[0]), file=sys.stderr)
        return 2
    found = 0
    for n, finds in enumerate(analyse(certs, dt.datetime.utcnow())[:limit], 1):
        for status, note in finds:
            if not silent:
                print(json.dumps({"certificate": n, "status": status, "note": note}) if nd
                      else "lutuw [%s] certificate #%d: %s" % (status, n, note))
            if status != "pass":
                found += 1
        if fail_fast and found:
            break
    if write:
        blocks = re.findall(r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", text, re.S)
        data = "\n".join(blocks[k] for k in chain_order(certs)) + "\n"
        if stdin:
            sys.stdout.write(data)
        else:
            with open(files[0] + ".fixed", "w", encoding="utf-8") as f:
                f.write(data)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
