"""
Our small evaluator (policy.py) against the one inside moto, on the same questions (Lab 7).

    python tools/compare_policies.py <course data folder>          needs moto; no server, nothing leaves the laptop

Every policy of the lab (three of the pipeline, five made by least()) is asked about every right in the recorded calls and in
the lab's questions. Then four special cases, where AWS's documentation says what is right.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import policy  # noqa: E402
from moto.iam.access_control import IAMPolicy, PermissionResult  # noqa: E402

data = Path(sys.argv[1])
lab = json.loads((data / "cloud_rights.json").read_text(encoding="utf-8"))
calls = json.loads((data / "cloud_calls.json").read_text(encoding="utf-8"))["calls"]


def theirs(document, action, resource):
    return IAMPolicy(json.dumps(document)).is_action_permitted(action, resource) == PermissionResult.PERMITTED


def ours(document, action, resource):
    return policy.decide(document, action, resource)[0] == "allowed"


policies = dict(lab["policies"], **{who: policy.least([c for c in calls if c["who"] == who]) for who in sorted({c["who"] for c in calls})})
questions = {(a, r) for c in calls for a, r in policy.rights(c)} | {(a, r) for _, a, r in lab["questions"]}
same = sum(ours(p, a, r) == theirs(p, a, r) for p in policies.values() for a, r in questions)
print(f"{len(policies)} policies, {len(questions)} questions: {same} of {len(policies) * len(questions)} answers are the same")

GET, BACKUP = "s3:GetObject", "arn:aws:s3:::isoko-backups/daily/2026-12-24.dump"
yes = {"Sid": "Yes", "Effect": "Allow", "Action": GET, "Resource": "arn:aws:s3:::isoko-backups/*"}
office = {"IpAddress": {"aws:SourceIp": "10.20.0.0/22"}}
cases = [("capital letters in an action", [dict(yes, Action="S3:getobject")], True),
         ("`?` for one sign", [dict(yes, Resource="arn:aws:s3:::isoko-backups/daily/2026-12-2?.dump")], True),
         ("a Deny whose condition is not true", [yes, dict(yes, Sid="No", Effect="Deny", Condition=office)], True),
         ("an Allow whose condition is not true", [dict(yes, Condition=office)], False)]
print(f"\n{'special case':<40}{'documentation':<15}{'policy.py':<11}moto")
for words, statements, right in cases:
    document = {"Statement": statements}
    try:
        other = theirs(document, GET, BACKUP)
    except Exception as e:  # noqa: BLE001
        other = type(e).__name__
    print(f"{words:<40}{str(right):<15}{str(ours(document, GET, BACKUP)):<11}{other}")
