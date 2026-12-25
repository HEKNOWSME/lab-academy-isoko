"""
Tests of Labs 11 and 12: the planner in small, the check of a plan, and the simulations of a cluster. No OpenTofu and no
Kubernetes. The two cluster tests read k8s_facts.json from the course data and are skipped without it.
"""
import json
import random
from pathlib import Path

import pytest

import infra
import plan_check

FACTS = next((p for p in (f / "courses/cloud-devops-labs/data" for f in Path(__file__).resolve().parents) if p.is_dir()), Path("missing"))
CODE = {"network.main": {"range": "10.0.0.0/16"},
        "group.data": {"network": "@network.main", "rules": [{"port": 5432, "from": "10.0.1.0/24"}]},
        "database.prices": {"group": "@group.data", "encrypted": False}}
STATE = {name: {"id": f"id-{n}", "values": values} for n, (name, values) in enumerate(CODE.items())}
IDS = {"@" + name: thing["id"] for name, thing in STATE.items()}
WORLD = {thing["id"]: infra.translate(thing["values"], IDS) for thing in STATE.values()}
FIXED = {"database": ["encrypted"]}


def change(address, actions, kind="terraform_data", **after):
    return {"address": address, "type": kind, "change": {"actions": actions, "after": after or None}}


def stops(*changes):
    return [wrong for _, wrong in plan_check.check({"resource_changes": list(changes)}) if wrong]


def test_no_difference_gives_an_empty_plan():
    assert infra.plan(CODE, STATE, FIXED) == []
    assert infra.plan(CODE, infra.refresh(STATE, WORLD), FIXED) == []


def test_the_four_answers():
    code = {**CODE, "database.prices": {**CODE["database.prices"], "encrypted": True}, "bucket.new": {}}
    del code["group.data"]
    assert [step[:2] for step in infra.plan(code, STATE, FIXED)] == [
        ("create", "bucket.new"), ("replace", "database.prices"), ("destroy", "group.data")]


def test_a_change_by_hand_is_seen_only_after_a_look():
    world = {**WORLD, "id-1": {**WORLD["id-1"], "rules": [{"port": 5432, "from": "0.0.0.0/0"}]}}
    assert infra.plan(CODE, STATE, FIXED) == []
    assert infra.plan(CODE, infra.refresh(STATE, world), FIXED) == [("change", "group.data", "rules")]
    del world["id-2"]
    assert ("create", "database.prices") in [s[:2] for s in infra.plan(CODE, infra.refresh(STATE, world), FIXED)]


def test_a_new_name_deletes_unless_it_is_written_down():
    code = {name.replace("prices", "isoko"): values for name, values in CODE.items()}
    steps = infra.plan(code, STATE, FIXED)
    assert [s[:2] for s in steps] == [("create", "database.isoko"), ("destroy", "database.prices")]
    assert infra.refuse(steps, ["database.isoko"]) == []          # the protection moved away with the name
    assert infra.refuse(steps, ["database.prices"]) == ["database.prices"]
    assert infra.plan(code, STATE, FIXED, moved={"database.prices": "database.isoko"}) == []


def test_the_order_and_a_circle():
    assert infra.waves(CODE) == [["network.main"], ["group.data"], ["database.prices"]]
    with pytest.raises(ValueError):
        infra.waves({"a.a": {"x": "@b.b"}, "b.b": {"x": "@a.a"}})


def test_the_check_stops_lost_data_open_doors_and_things_without_an_owner():
    tags = {"env": "production"}
    assert stops(change("machine", ["update"], input={"tags": tags}), change("old", ["no-op"])) == []
    assert stops(change("module.p.terraform_data.database", ["delete", "create"], input={"tags": tags})) == ["it holds data, and this plan deletes it"]
    assert stops(change("module.p.terraform_data.database", ["delete"])) == ["it holds data, and this plan deletes it"]
    assert stops(change("terraform_data.disk", ["create"], input={"gigabytes": 100})) == ["a new thing without the tag env"]
    rules = [{"port": 443, "from": "0.0.0.0/0"}, {"port": 5432, "from": "10.0.1.0/24"}]
    door = dict(kind="local_file", filename="server/firewall.json")
    assert stops(change("local_file.firewall", ["create"], content=json.dumps(rules), **door)) == []
    rules[1]["from"] = "0.0.0.0/0"
    assert stops(change("local_file.firewall", ["create"], content=json.dumps(rules), **door)) == ["port 5432 is open for everybody"]


@pytest.fixture
def cluster(monkeypatch):
    if not (FACTS / "k8s_facts.json").exists():
        pytest.skip("needs k8s_facts.json from the course data")
    monkeypatch.chdir(FACTS)
    import cluster
    return cluster


def test_a_second_copy_on_another_machine_helps(cluster):
    times = range(600)
    one = cluster.outage(times, ["a"], ["a"], random.Random(1))
    two = cluster.outage(times, ["a", "b"], ["a"], random.Random(1))
    assert one == (360, 360, True)
    assert two[0] < 50 and two[2]
    assert cluster.outage(times, ["a"], ["a"], random.Random(1), back=30) == (30, 30, False)
    assert cluster.outage(times, ["a", "b", "c"], ["a", "b"], random.Random(1))[1:] == (float("inf"), False)


def test_probes_repair_and_do_harm(cluster):
    me, both = ("program",), ("program", "database")
    assert cluster.live(hang_at=300)[:2] == (3302, 0)
    assert cluster.live(me, me, hang_at=300)[:2] == (54, 1)
    assert cluster.live(me, me, start=45)[0] == 3600
    assert cluster.live(me, me, start=45, startup=30)[:2] == (45, 0)
    assert cluster.live(both, both, db_down=(600, 900), needs_db=True)[0] > 300
    assert cluster.live(me, me, db_down=(600, 900), needs_db=True)[0] == 2
