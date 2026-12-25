"""
The pipeline's key, before and after (Lab 7 of the course), on the pretend cloud of cloud.py. In another terminal first:

    moto_server -H 127.0.0.1 -p 8300

It makes an invented account, tries a key that may do everything, gives the same user the small policy, and then changes the
stored key for keys that live one hour. Every key here is made up by the pretend cloud.
"""
import json
import urllib.request

from botocore.exceptions import ClientError

from cloud import CLOUD, bucket, client

BACKUP = {"Bucket": "isoko-backups", "Key": "daily/2026-12-24.dump"}
RELEASE = {"Bucket": "isoko-releases", "Key": "images/2026-12-22.json"}


def moto(path, body):
    """A command for the pretend cloud itself. The real one has nothing like this."""
    request = urllib.request.Request(CLOUD + path, data=body, headers={"Content-Type": "text/plain"}, method="POST")
    urllib.request.urlopen(request, timeout=10).close()


def keys_for(iam, user, policy):
    iam.create_user(UserName=user)
    iam.put_user_policy(UserName=user, PolicyName="rights", PolicyDocument=json.dumps(policy))
    key = iam.create_access_key(UserName=user)["AccessKey"]
    return key["AccessKeyId"], key["SecretAccessKey"]


def attempt(words, call, **params):
    try:
        call(**params)
        print(f"   ok       {words}")
    except ClientError as e:
        print(f"   REFUSED  {words}\n            {e.response['Error']['Code']}: {e.response['Error']['Message']}")


def work(title, keys):
    """What a pipeline does, and what a thief would try with its key."""
    print(title)
    s3, iam = client("s3", *keys), client("iam", *keys)
    attempt("save a release", s3.put_object, **RELEASE, Body=b"{}")
    attempt("delete a backup", s3.delete_object, **BACKUP)
    attempt("save an empty file over a backup", s3.put_object, **BACKUP, Body=b"")
    attempt("make a new key", iam.create_access_key, UserName="pipeline")


with open("cloud_rights.json", encoding="utf-8") as f:
    policies = json.load(f)["policies"]
for statement in policies["small"]["Statement"]:        # moto 5.2.7 compares the resource only for S3; for other services
    if "ssm" in str(statement["Action"]):
        statement["Resource"] = "*"                     # it wants "*". In the real cloud, keep the two exact names.

moto("/moto-api/reset", b"")
for name in ("isoko-releases", "isoko-backups"):
    bucket(client("s3"), name)
client("s3").put_object(**BACKUP, Body=b"yesterday")
engineer = client("iam", *keys_for(client("iam"), "engineer", policies["today"]))
old = keys_for(client("iam"), "pipeline", policies["today"])
trust = {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"AWS": "*"}, "Action": "sts:AssumeRole"}]}
role = client("iam").create_role(RoleName="isoko-pipeline", AssumeRolePolicyDocument=json.dumps(trust))["Role"]["Arn"]
client("iam").put_role_policy(RoleName="isoko-pipeline", PolicyName="rights", PolicyDocument=json.dumps(policies["small"]))
short = client("sts").assume_role(RoleArn=role, RoleSessionName="release-2026-12-22")["Credentials"]
moto("/moto-api/reset-auth", b"0")                      # from here on, the pretend cloud checks keys and rights

work("1. the stored key today: everything is open", old)
engineer.put_user_policy(UserName="pipeline", PolicyName="rights", PolicyDocument=json.dumps(policies["small"]))
work("2. the same key, with the small policy", old)
work(f"3. keys for a role, good until {short['Expiration']:%H:%M} UTC", (short["AccessKeyId"], short["SecretAccessKey"], short["SessionToken"]))
engineer.delete_access_key(UserName="pipeline", AccessKeyId=old[0])
print("4. the stored key is deleted")
attempt("save a release with the old key", client("s3", *old).put_object, **RELEASE, Body=b"{}")
moto("/moto-api/reset-auth", b"inf")
