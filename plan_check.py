"""
Read a plan before a person reads it (Lab 11 of the course). A pipeline runs these three lines for every proposed change:

    tofu plan -out=plan.bin
    tofu show -json plan.bin > plan.json
    python plan_check.py plan.json                      exit code 1: stop, a person must look at it

plan.json contains every password in plain text: delete it after the check, and never attach it to a pull request.
"""
import json
import sys

KEEP = ("database", "backups")                          # things that hold data: nobody deletes them without a talk
WEB = {80, 443}                                         # ports that everybody may reach


def open_ports(after):
    """The ports of a firewall file that everybody may reach, without the ones for the web."""
    if not str(after.get("filename", "")).endswith("firewall.json"):
        return []
    return [rule["port"] for rule in json.loads(after["content"]) if rule["from"] == "0.0.0.0/0" and rule["port"] not in WEB]


def check(plan):
    """(what will happen, what is wrong with it or "") for every change in the plan."""
    found = []
    for thing in plan.get("resource_changes", []):
        actions, after = thing["change"]["actions"], thing["change"]["after"] or {}
        if actions in (["no-op"], ["read"]):
            continue
        rented = after.get("input") if thing["type"] == "terraform_data" else after if "tags" in after else None
        wrong = ""
        if "delete" in actions and any(word in thing["address"] for word in KEEP):
            wrong = "it holds data, and this plan deletes it"
        elif "create" in actions and rented is not None and not (rented.get("tags") or {}).get("env"):
            wrong = "a new thing without the tag env"
        elif open_ports(after):
            wrong = f"port {open_ports(after)[0]} is open for everybody"
        found.append((f"{' and '.join(actions)}: {thing['address']}", wrong))
    return found


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8-sig") as f:
        lines = check(json.load(f))
    for what, wrong in lines:
        print(f"{'STOP' if wrong else 'ok':<5} {what}" + (f"\n      {wrong}" if wrong else ""))
    stops = sum(bool(wrong) for _, wrong in lines)
    print(f"{len(lines)} changes, {stops} to talk about")
    sys.exit(1 if stops else 0)
