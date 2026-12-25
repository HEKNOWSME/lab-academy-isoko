"""
Who may do what? A small policy evaluator (Lab 7 of the course), for policies in the format of AWS IAM.

It knows the rules that decide most cases: everything is forbidden until a statement allows it; a matching Deny always
wins; `*` and `?`; and three kinds of conditions. It does not know the other kinds of policies of the real cloud (of a
bucket, of an organization, boundaries), so it is a tool to think and to test with, not a proof.
"""
import re
from ipaddress import ip_address, ip_network


def listed(value):
    return value if isinstance(value, list) else [value]


def matches(pattern, text):
    """`*` stands for any text, `?` for exactly one sign. All other signs mean themselves."""
    return re.fullmatch(re.escape(pattern).replace(r"\*", ".*").replace(r"\?", "."), text) is not None


TESTS = {"StringEquals": lambda want, got: want == got, "StringLike": matches,
         "IpAddress": lambda want, got: ip_address(got) in ip_network(want)}


def holds(conditions, context):
    """Every condition must be true. A value that the request does not carry makes its condition false."""
    return all(key in context and any(TESTS[kind](want, context[key]) for want in listed(wants))
               for kind, keys in conditions.items() for key, wants in keys.items())


def decide(policy, action, resource, context=None):
    """Return ("allowed" or "denied", the name of the statement that decided)."""
    answer = ("denied", "nothing allows it")
    for s in listed(policy["Statement"]):
        if (any(matches(a.lower(), action.lower()) for a in listed(s["Action"]))
                and any(matches(r, resource) for r in listed(s.get("Resource", "*")))
                and holds(s.get("Condition", {}), context or {})):
            if s["Effect"] == "Deny":
                return "denied", s["Sid"]               # an explicit deny ends the search
            answer = ("allowed", s["Sid"])
    return answer


NEEDS = {"ListObjectsV2": ["s3:ListBucket"], "HeadObject": ["s3:GetObject"], "CopyObject": ["s3:GetObject", "s3:PutObject"]}


def rights(call):
    """The rights that one recorded call needs: pairs of action and resource. Their names are not always the call's name."""
    needed = NEEDS.get(call["call"], [f"{call['service']}:{call['call']}"])
    on = [call["on"]] if len(needed) == 1 else [call["from"], call["on"]]
    return list(zip(needed, on))


def widened(arn):
    """isoko-backups/daily/2026-11-03.dump -> isoko-backups/daily/*: the first folder, because names change every day."""
    head, _, rest = arn.partition("/")
    return f"{head}/{rest.split('/')[0]}/*" if arn.startswith("arn:aws:s3:::") and "/" in rest else arn


def least(calls):
    """The smallest policy that allows these calls: one statement per action."""
    needed = {}
    for call in calls:
        for action, arn in rights(call):
            needed.setdefault(action, set()).add(widened(arn))
    return {"Version": "2012-10-17", "Statement": [
        {"Sid": action.split(":")[1], "Effect": "Allow", "Action": action, "Resource": sorted(arns)}
        for action, arns in sorted(needed.items())]}
