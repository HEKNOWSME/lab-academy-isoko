"""
A pretend cloud on your own laptop (Labs 7 and 8 of the course). Start it first, in another terminal:

    moto_server -H 127.0.0.1 -p 8300

Every program of these labs gets its clients here. The keys are made up, and nothing can leave the laptop: real settings
and keys of this computer are switched off, every address is 127.0.0.1, and a request to any other place is an error.
"""
import os
from urllib.parse import urlsplit

for name in [n for n in os.environ if n.startswith("AWS_")]:
    del os.environ[name]                                # forget real settings of this terminal, without reading them
CLOUD = "http://127.0.0.1:8300"
os.environ.update(AWS_CONFIG_FILE=os.devnull, AWS_SHARED_CREDENTIALS_FILE=os.devnull, AWS_EC2_METADATA_DISABLED="true",
                  AWS_ENDPOINT_URL=CLOUD, AWS_DEFAULT_REGION="af-south-1", NO_PROXY="127.0.0.1")

import boto3                                            # noqa: E402  only after the lines above
from botocore.config import Config                      # noqa: E402


def stay_home(request, **_):
    if urlsplit(request.url).hostname != "127.0.0.1":
        raise RuntimeError(f"stopped: this request wanted to leave the laptop, to {urlsplit(request.url).hostname}")


def client(service, key="made-up", secret="made-up", token=None):
    """A boto3 client that talks only to the pretend cloud."""
    c = boto3.client(service, endpoint_url=CLOUD, aws_access_key_id=key, aws_secret_access_key=secret, aws_session_token=token,
                     config=Config(s3={"addressing_style": "path"}, retries={"total_max_attempts": 1}))
    c.meta.events.register("before-send", stay_home)
    return c


def bucket(s3, name):
    s3.create_bucket(Bucket=name, CreateBucketConfiguration={"LocationConstraint": "af-south-1"})
