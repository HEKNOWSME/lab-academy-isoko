"""
Look for things that cost money and do nothing (Lab 10 of the course). In another terminal first: moto_server -H 127.0.0.1 -p 8300

    python waste_check.py                       build Isoko's November in the pretend cloud, then check it (once: a second run builds it twice)

The check only asks questions (describe_...). It changes nothing: a person looks at each line before something is deleted.
cloud_prices.json comes with the downloaded lesson.
"""
import json
import sys

from cloud import client

HOURS = 730                                             # an average month
ec2 = client("ec2")
with open("cloud_prices.json", encoding="utf-8") as f:
    price = json.load(f)["prices"]


def tags(kind, **values):
    return [{"ResourceType": kind, "Tags": [{"Key": k, "Value": v} for k, v in values.items()]}]


def build():
    """Two machines, a disk that lost its machine, a NAT gateway and one address too many."""
    vpc = ec2.create_vpc(CidrBlock="10.30.0.0/16")["Vpc"]["VpcId"]
    subnet = ec2.create_subnet(VpcId=vpc, CidrBlock="10.30.0.0/24")["Subnet"]["SubnetId"]
    image = ec2.describe_images()["Images"][0]["ImageId"]
    for name, env in (("isoko", "production"), ("isoko-staging", "staging")):
        ec2.run_instances(ImageId=image, InstanceType="t4g.small", MinCount=1, MaxCount=1, SubnetId=subnet,
                          TagSpecifications=tags("instance", Name=name, project="isoko", env=env))
    ec2.create_volume(AvailabilityZone="af-south-1a", Size=100, VolumeType="gp3", TagSpecifications=tags("volume", Name="import-try-disk"))
    address = ec2.allocate_address(Domain="vpc")["AllocationId"]
    ec2.create_nat_gateway(SubnetId=subnet, AllocationId=address)
    ec2.allocate_address(Domain="vpc")


def named(thing):
    return {t["Key"]: t["Value"] for t in thing.get("Tags", [])}


def check():
    """(dollars a month, what it is) for everything that needs a look."""
    found = []
    for disk in ec2.describe_volumes(Filters=[{"Name": "status", "Values": ["available"]}])["Volumes"]:
        found.append((disk["Size"] * price["disk_gb_month"], f"disk {named(disk).get('Name', disk['VolumeId'])}, {disk['Size']} GB: no machine uses it"))
    gateways = ec2.describe_nat_gateways()["NatGateways"]
    at_work = {a["AllocationId"] for gateway in gateways for a in gateway["NatGatewayAddresses"]}
    for _ in gateways:
        found.append((HOURS * (price["nat_hour"] + price["address_hour"]), "NAT gateway with its address: who needs it?"))
    for address in ec2.describe_addresses()["Addresses"]:
        if "AssociationId" not in address and address["AllocationId"] not in at_work:
            found.append((HOURS * price["idle_address_hour"], "public address that belongs to nothing"))
    for group in ec2.describe_instances(Filters=[{"Name": "instance-state-name", "Values": ["running"]}])["Reservations"]:
        for machine in group["Instances"]:
            if named(machine).get("env") != "production":
                hour = price[f"machine_hour {machine['InstanceType']}"]
                found.append((HOURS * hour, f"machine {named(machine).get('Name', '?')}: runs, and is not production"))
    return sorted(found, reverse=True)


if __name__ == "__main__":
    build()
    lines = check()
    for dollars, words in lines:
        print(f"{dollars:>7.2f}  {words}")
    print(f"{sum(d for d, _ in lines):>7.2f}  dollars a month to talk about")
    sys.exit(1 if lines else 0)                         # exit code 1: a nightly job can send a mail (Lab 5)
