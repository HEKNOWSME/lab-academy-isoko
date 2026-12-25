"""Follow a name to its lock: DNS, then TCP, then TLS.    python lock.py pypi.org"""
import socket
import ssl
import sys
import time
from datetime import datetime, timezone

host = sys.argv[1] if len(sys.argv) > 1 else "pypi.org"
t = time.perf_counter()
addresses = sorted({info[4][0] for info in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)})
print(f"DNS  {host}: {', '.join(addresses)}  ({(time.perf_counter() - t) * 1000:.0f} ms)")

t = time.perf_counter()
with socket.create_connection((host, 443), timeout=10) as tcp:
    print(f"TCP  connected to {tcp.getpeername()[0]} port 443  ({(time.perf_counter() - t) * 1000:.0f} ms)")
    t = time.perf_counter()
    with ssl.create_default_context().wrap_socket(tcp, server_hostname=host) as tls:
        cert = tls.getpeercert()
        print(f"TLS  {tls.version()}, checked by Python  ({(time.perf_counter() - t) * 1000:.0f} ms)")
names = [value for kind, value in cert["subjectAltName"] if kind == "DNS"]
end = datetime.fromtimestamp(ssl.cert_time_to_seconds(cert["notAfter"]), timezone.utc)
issuer = dict(x[0] for x in cert["issuer"])
print(f"     names: {', '.join(names[:4])}{' ...' if len(names) > 4 else ''}")
print(f"     signed by: {issuer.get('organizationName')}, {issuer.get('commonName')}")
print(f"     valid until {end:%d %B %Y}: {(end - datetime.now(timezone.utc)).days} days left")
