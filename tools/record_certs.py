"""Record the certificate chains of a few public HTTPS servers (facts, no keys): subject, names, issuer, dates.

    python -I record_certs.py out.json host1 host2 ...
"""
import json
import socket
import ssl
import sys
import time
from datetime import datetime, timezone


def name(parts):
    """getpeercert()'s ((('commonName', 'x'),), ...) -> {'commonName': 'x', ...}"""
    return {k: v for rdn in parts for k, v in rdn}


def decode(der):
    """DER bytes (Python 3.14's verified chain) -> the same dict as getpeercert(), via a PEM file."""
    import os
    import tempfile
    if hasattr(der, "get_info"):
        return der.get_info()
    fd, path = tempfile.mkstemp(suffix=".pem")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(ssl.DER_cert_to_PEM_cert(der))
        return ssl._ssl._test_decode_cert(path)
    finally:
        os.remove(path)


def iso(text):
    return datetime.fromtimestamp(ssl.cert_time_to_seconds(text), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def record(host):
    ctx = ssl.create_default_context()
    started = time.perf_counter()
    with socket.create_connection((host, 443), timeout=10) as raw:
        connected = time.perf_counter()
        with ctx.wrap_socket(raw, server_hostname=host) as tls:
            done = time.perf_counter()
            chain = [decode(c) for c in tls.get_verified_chain()]
            version, cipher = tls.version(), tls.cipher()[0]
    certs = []
    for info in chain:
        certs.append({
            "subject": name(info.get("subject", ())).get("commonName") or name(info.get("subject", ())).get("organizationName"),
            "names": [v for k, v in info.get("subjectAltName", ()) if k == "DNS"],
            "issuer": name(info.get("issuer", ())).get("commonName"),
            "issuer_org": name(info.get("issuer", ())).get("organizationName"),
            "not_before": iso(info["notBefore"]),
            "not_after": iso(info["notAfter"]),
        })
    return {"host": host, "tls": version, "cipher": cipher,
            "tcp_ms": round((connected - started) * 1000), "tls_ms": round((done - connected) * 1000), "chain": certs}


if __name__ == "__main__":
    out, hosts = sys.argv[1], sys.argv[2:]
    rows = []
    for h in hosts:
        try:
            rows.append(record(h))
            print(h, "ok")
        except Exception as error:  # noqa: BLE001
            print(h, "failed:", type(error).__name__, error)
    json.dump({"recorded": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "servers": rows},
              open(out, "w", encoding="utf-8"), indent=1)
