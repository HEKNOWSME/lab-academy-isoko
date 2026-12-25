"""
Tests of Labs 7 and 8: rights, private networks and signed links. No server and no account; the last one needs boto3 and is
skipped without it.
"""
from datetime import datetime, timedelta, timezone

import pytest

import network
import policy
import signed

BACKUP = "arn:aws:s3:::isoko-backups/daily/2026-12-24.dump"
NOW = datetime(2026, 12, 25, 9, 0, tzinfo=timezone.utc)
HOST = "isoko-photos.s3.af-south-1.amazonaws.com"


def rule(effect="Allow", action="s3:GetObject", resource="arn:aws:s3:::isoko-backups/*", **more):
    return {"Sid": effect, "Effect": effect, "Action": action, "Resource": resource, **more}


def answer(*statements, action="s3:GetObject", resource=BACKUP, context=None):
    return policy.decide({"Statement": list(statements)}, action, resource, context)[0]


def test_nothing_is_allowed_without_a_statement():
    assert answer() == "denied"
    assert answer(rule(), action="s3:PutObject") == "denied"


def test_a_deny_wins_in_any_order():
    assert answer(rule(), rule("Deny")) == answer(rule("Deny"), rule()) == "denied"


def test_a_bucket_and_its_objects_are_two_things():
    assert answer(rule(action="s3:*", resource="arn:aws:s3:::isoko-backups")) == "denied"
    assert answer(rule(action="s3:*"), action="s3:ListBucket", resource="arn:aws:s3:::isoko-backups") == "denied"


def test_signs_and_capital_letters():
    assert answer(rule(action="S3:getobject")) == "allowed"                      # actions: capital letters do not matter
    assert answer(rule(resource=BACKUP.upper())) == "denied"                     # resources: they do
    assert answer(rule(resource=BACKUP.replace("24", "2?"))) == "allowed"
    assert answer(rule(resource="arn:aws:s3:::isoko.backups/*")) == "denied"     # a dot is only a dot


def test_a_condition_without_a_value_is_false():
    office = {"IpAddress": {"aws:SourceIp": "10.20.0.0/22"}}
    assert answer(rule(Condition=office), context={"aws:SourceIp": "10.20.3.7"}) == "allowed"
    assert answer(rule(Condition=office), context={"aws:SourceIp": "10.20.4.1"}) == "denied"
    assert answer(rule(Condition=office)) == "denied"
    assert answer(rule(), rule("Deny", Condition=office)) == "allowed"


def test_the_smallest_policy_allows_its_own_calls():
    copy = {"service": "s3", "call": "CopyObject", "from": BACKUP, "on": "arn:aws:s3:::isoko-backups/monthly/2026-12.dump"}
    listing = {"service": "s3", "call": "ListObjectsV2", "on": "arn:aws:s3:::isoko-backups"}
    small = policy.least([copy, listing])
    assert all(policy.decide(small, *right)[0] == "allowed" for call in (copy, listing) for right in policy.rights(call))
    assert policy.decide(small, "s3:PutObject", BACKUP)[0] == "denied"


def test_the_longest_prefix_wins():
    table = [["0.0.0.0/0", "nat"], ["10.30.0.0/16", "local"], ["10.30.20.0/24", "special"]]
    assert [network.next_stop(table, a) for a in ("10.30.20.10", "10.30.10.10", "198.51.100.7")] == ["special", "local", "nat"]
    assert network.next_stop([["10.30.0.0/16", "local"]], "198.51.100.7") is None


def test_the_example_of_the_documentation():
    link = signed.make("GET", "https://examplebucket.s3.amazonaws.com/test.txt", "AKIAIOSFODNN7EXAMPLE",
                       "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY", "us-east-1", datetime(2013, 5, 24, tzinfo=timezone.utc), 86400)
    assert link.endswith("aeeed9bbccd4d02ee5c0109b86d86835f995330da4c265957d157751f604d404")


def test_a_link_opens_one_thing_for_some_time():
    link = signed.make("PUT", f"https://{HOST}/2026/board.jpg", "KEY", "secret", "af-south-1", NOW, 900)
    ask = lambda method="PUT", link=link, seconds=60, keys={"KEY": "secret"}: signed.check(  # noqa: E731, B006
        method, link, {"host": HOST}, keys, NOW + timedelta(seconds=seconds))
    assert ask() == ask(seconds=900) == "ok"
    assert ask(seconds=901) == "the link has expired"
    assert ask("GET") == ask(link=link.replace("board", "other")) == ask(keys={"KEY": "wrong"}) == "the signature does not match"
    assert ask(keys={"OTHER": "secret"}) == "unknown key"
    assert ask(keys={"KEY": ("secret", NOW)}) == "the key that signed it has ended"
    assert ask(link=link.split("?")[0]) == "this is not a signed link"


def test_nothing_leaves_the_laptop():
    pytest.importorskip("boto3")
    import os
    before = dict(os.environ)
    try:
        import cloud
        assert cloud.client("s3").meta.endpoint_url == cloud.CLOUD == "http://127.0.0.1:8300"
        far = cloud.client("s3")
        far.meta.events.register_first("before-send", lambda request, **_: setattr(request, "url", "https://s3.example.com/"))
        with pytest.raises(RuntimeError, match="wanted to leave the laptop"):
            far.list_buckets()
    finally:
        os.environ.clear()
        os.environ.update(before)
