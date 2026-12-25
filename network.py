"""
Walk through a private network by hand (Lab 8 of the course): routes, security groups, public addresses.

    net = json.load(open("isoko_network.json"))
    walk(net, "phone", "database", 5432)       -> (False, ["no public address: ..."])

It knows the rules that decide most cases in a cloud network of today. It leaves out network ACLs (a second list of rules for
a whole subnet; the one that you get at the start lets everything through) and rules for outgoing traffic.
"""
from ipaddress import ip_address, ip_network


def next_stop(table, address):
    """The longest prefix wins: of all routes that fit, take the most exact one. None: there is no way."""
    fits = [(ip_network(net).prefixlen, target) for net, target in table if ip_address(address) in ip_network(net)]
    return max(fits)[1] if fits else None


def subnet_of(net, address):
    return next((name for name, s in net["subnets"].items() if ip_address(address) in ip_network(s["network"])), None)


def lets_in(net, machine, port, address, group):
    """Does a rule of this machine's security group open the port for this sender?"""
    return next((f"{r['port']} from {r['from']}" for r in net["groups"][machine["group"]] if r["port"] == port and
                 (r["from"] == f"group {group}" or "/" in r["from"] and ip_address(address) in ip_network(r["from"]))), None)


def walk(net, start, goal, port):
    """One question from `start` to `goal`. Return whether it arrives, and each step on the way."""
    machines, outside = net["machines"], net["outside"]
    if start in outside:                                # from the internet
        me = machines[goal]
        if not me.get("public"):
            return False, [f"no public address: from the internet, there is no {goal}"]
        subnet = net["subnets"][subnet_of(net, me["address"])]
        if next_stop(net["tables"][subnet["table"]], outside[start]) != "internet":
            return False, [f"table {subnet['table']}: no way to and from the internet"]
        rule = lets_in(net, me, port, outside[start], None)
        steps = [f"internet -> {me['public']}"]
        return (True, steps + [f"group {me['group']} opens {rule}"]) if rule else (False, steps + [f"group {me['group']}: closed"])
    me = machines[start]
    table = net["subnets"][subnet_of(net, me["address"])]["table"]
    target = next_stop(net["tables"][table], machines[goal]["address"] if goal in machines else outside[goal])
    steps = [f"table {table}: to {target or 'nowhere'}"]
    if target is None:
        return False, steps
    if target == "internet" and not me.get("public"):
        return False, steps + [f"{start} has no public address"]
    if target != "local":                               # it leaves the network: through the NAT, or a door to the storage
        return True, steps
    rule = lets_in(net, machines[goal], port, me["address"], me["group"])
    group = machines[goal]["group"]
    return (True, steps + [f"group {group} opens {rule}"]) if rule else (False, steps + [f"group {group}: closed"])
