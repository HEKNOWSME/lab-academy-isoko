"""
Look for open doors in a cloud network (Lab 8 of the course). In another terminal first: moto_server -H 127.0.0.1 -p 8300

    python network_check.py                     build Isoko's network in the pretend cloud, then check it
    python network_check.py --mistake           the same, after a colleague "only wanted to look at the data from home"

The check only asks questions (describe_...). It reads what the cloud says, not what somebody planned.
"""
import json
import sys
from ipaddress import ip_network

from cloud import client

WEB = {80, 443}                                         # ports that everybody may reach
ec2 = client("ec2")


def build(plan, mistake):
    """The network of isoko_network.json in the pretend cloud. Lab 11 does this with infrastructure as code."""
    vpc = ec2.create_vpc(CidrBlock=plan["network"])["Vpc"]["VpcId"]
    internet = ec2.create_internet_gateway()["InternetGateway"]["InternetGatewayId"]
    ec2.attach_internet_gateway(InternetGatewayId=internet, VpcId=vpc)
    tables = {name: ec2.create_route_table(VpcId=vpc)["RouteTable"]["RouteTableId"] for name in plan["tables"]}
    ec2.create_route(RouteTableId=tables["public"], DestinationCidrBlock="0.0.0.0/0", GatewayId=internet)
    for name, subnet in plan["subnets"].items():
        made = ec2.create_subnet(VpcId=vpc, CidrBlock=subnet["network"])["Subnet"]["SubnetId"]
        ec2.create_tags(Resources=[made], Tags=[{"Key": "Name", "Value": name}])
        ec2.associate_route_table(RouteTableId=tables[subnet["table"]], SubnetId=made)
    groups = {name: ec2.create_security_group(GroupName=name, Description=name, VpcId=vpc)["GroupId"] for name in plan["groups"]}
    for name, rules in plan["groups"].items():
        for rule in rules + ([{"port": 5432, "from": "0.0.0.0/0"}] if mistake and name == "data" else []):
            sender = {"IpRanges": [{"CidrIp": rule["from"]}]} if "/" in rule["from"] else \
                {"UserIdGroupPairs": [{"GroupId": groups[rule["from"].removeprefix("group ")]}]}
            ec2.authorize_security_group_ingress(GroupId=groups[name], IpPermissions=[
                {"IpProtocol": "tcp", "FromPort": rule["port"], "ToPort": rule["port"], **sender}])
    return vpc


def check(vpc):
    here = [{"Name": "vpc-id", "Values": [vpc]}]
    public = {a["SubnetId"] for table in ec2.describe_route_tables(Filters=here)["RouteTables"]
              if any((r.get("GatewayId") or "").startswith("igw-") for r in table["Routes"])
              for a in table["Associations"] if "SubnetId" in a}
    for subnet in sorted(ec2.describe_subnets(Filters=here)["Subnets"], key=lambda s: ip_network(s["CidrBlock"])):
        name = next((t["Value"] for t in subnet.get("Tags", []) if t["Key"] == "Name"), subnet["SubnetId"])
        print(f"  subnet {name:<9} {subnet['CidrBlock']:<14} {'PUBLIC' if subnet['SubnetId'] in public else 'private'}")
    found = 0
    for group in ec2.describe_security_groups(Filters=here)["SecurityGroups"]:
        for rule in group["IpPermissions"]:
            everybody = [r["CidrIp"] for r in rule["IpRanges"] if r["CidrIp"] == "0.0.0.0/0"] + \
                [r["CidrIpv6"] for r in rule.get("Ipv6Ranges", []) if r["CidrIpv6"] == "::/0"]
            ports = range(rule["FromPort"], rule["ToPort"] + 1) if "FromPort" in rule else range(65536)
            if everybody and not set(ports) <= WEB:
                found += 1
                print(f"  OPEN DOOR: group {group['GroupName']} lets everybody in on port {ports[0]}" + (f" to {ports[-1]}" if len(ports) > 1 else ""))
    print(f"  open doors: {found}")
    return found


if __name__ == "__main__":
    with open("isoko_network.json", encoding="utf-8") as f:
        network = build(json.load(f), "--mistake" in sys.argv)
    sys.exit(1 if check(network) else 0)                # exit code 1: a pipeline can stop on it (Lab 5)
