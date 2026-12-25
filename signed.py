"""
Signed links by hand (Lab 8 of the course): AWS Signature Version 4 in the address, as S3 uses it. Standard library only.

    link = make("PUT", "https://isoko-photos.s3.af-south-1.amazonaws.com/2026/board.jpg", key_id, secret, "af-south-1", now, 900)
    check("PUT", link, {"host": "..."}, {key_id: secret}, now)          -> "ok", or the reason why not

The same function signature() makes a link and checks one: the storage knows the secret too, so it can do the same sum.
"""
import hashlib
import hmac
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl, quote, urlsplit

TIME = "%Y%m%dT%H%M%SZ"


def mac(key, text):
    return hmac.new(key, text.encode(), hashlib.sha256).digest()


def signature(method, link, headers, secret):
    """The signature that this request must have: a fingerprint of the method, the path, the settings and the signed headers."""
    parts = urlsplit(link)
    asked = dict(parse_qsl(parts.query))
    settings = "&".join(f"{quote(k, safe='-_.~')}={quote(v, safe='-_.~')}" for k, v in sorted(asked.items()) if k != "X-Amz-Signature")
    names = asked["X-Amz-SignedHeaders"].split(";")
    request = "\n".join([method, parts.path, settings, *(f"{n}:{headers.get(n, '')}" for n in names), "",
                         asked["X-Amz-SignedHeaders"], "UNSIGNED-PAYLOAD"])
    scope = asked["X-Amz-Credential"].split("/", 1)[1]   # day/region/s3/aws4_request
    text = "\n".join(["AWS4-HMAC-SHA256", asked["X-Amz-Date"], scope, hashlib.sha256(request.encode()).hexdigest()])
    key = ("AWS4" + secret).encode()
    for part in scope.split("/"):                        # a key for one day, one region and one service
        key = mac(key, part)
    return mac(key, text).hex()


def make(method, address, key_id, secret, region, now, seconds, headers=None):
    """A link that allows one method on one address for some seconds."""
    headers = {"host": urlsplit(address).netloc, **(headers or {})}
    settings = {"X-Amz-Algorithm": "AWS4-HMAC-SHA256", "X-Amz-Credential": f"{key_id}/{now:%Y%m%d}/{region}/s3/aws4_request",
                "X-Amz-Date": now.strftime(TIME), "X-Amz-Expires": str(seconds), "X-Amz-SignedHeaders": ";".join(sorted(headers))}
    link = address + "?" + "&".join(f"{k}={quote(v, safe='-_.~')}" for k, v in settings.items())
    return link + "&X-Amz-Signature=" + signature(method, link, headers, secret)


def check(method, link, headers, secrets, now):
    """What the storage does with a link. `secrets` is {key id: secret}, or {key id: (secret, the end of this key)}."""
    asked = dict(parse_qsl(urlsplit(link).query))
    try:
        known = secrets.get(asked["X-Amz-Credential"].split("/")[0])
        ends = datetime.strptime(asked["X-Amz-Date"], TIME).replace(tzinfo=timezone.utc) + timedelta(seconds=int(asked["X-Amz-Expires"]))
        if known is None:
            return "unknown key"
        secret, key_ends = known if isinstance(known, tuple) else (known, None)
        if key_ends and now > key_ends:
            return "the key that signed it has ended"
        if now > ends:
            return "the link has expired"
        good = hmac.compare_digest(signature(method, link, headers, secret), asked["X-Amz-Signature"])
        return "ok" if good else "the signature does not match"
    except (KeyError, ValueError):
        return "this is not a signed link"
