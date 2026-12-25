"""
Lab 12: play the laptop part on a real Kubernetes (kind) and write down what happens. About 10 minutes, needs Docker.

    python tools/record_cluster.py <recording.json> [--kind kind] [--kubectl kubectl]
    python tools/record_cluster.py --dry-run            only print the commands

It makes a cluster with the name `isoko` (one control plane, three workers), and deletes it at the end, also after an error. It keeps
the images. It uses its own kubeconfig in a temporary folder and never reads the one of this computer. Port 8360 on 127.0.0.1.
Disk: the cluster takes about 5 GB, and it refuses to start with less than 15 GB free. Then: python tools/cluster_data.py <course data folder> <recording.json>
"""
import argparse
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
NODE_IMAGE = "kindest/node:v1.37.0@sha256:a1ed56cfb0e7b93589bdf97c8cd566405a265939e3620fc4f5de89adff580ae5"     # kind 0.33.0
ISOKO, URL = "isoko:1.1.0", "http://127.0.0.1:8360/prices?market=Kabuga&item=Beans%20(dry)"
args = argparse.ArgumentParser()
args.add_argument("out", nargs="?", type=Path)
args.add_argument("--kind", default="kind")
args.add_argument("--kubectl", default="kubectl")
args.add_argument("--dry-run", action="store_true")
a = args.parse_args()
if not a.dry_run and not a.out:
    args.error("where should the recording go?")
if not a.dry_run and shutil.disk_usage(HERE).free < 15e9:
    sys.exit("less than 15 GB free: not started")

folder = Path(tempfile.mkdtemp(prefix="claudios-test-kind-"))
env = {k: v for k, v in os.environ.items() if not k.startswith(("KUBE", "AWS_"))} | {"KUBECONFIG": str(folder / "kubeconfig")}
steps, begun = [], time.monotonic()


def run(*command, name=None, stdin=None, check=True, quiet=False):
    """One command. With a name, the command, its output and its seconds go into the recording."""
    if not quiet or a.dry_run:
        print("$", " ".join(command), flush=True)
    if a.dry_run:
        return ""
    program = {"kind": a.kind, "kubectl": a.kubectl}.get(command[0], command[0])
    start = time.monotonic()
    done = subprocess.run([program, *command[1:]], cwd=HERE, env=env, input=stdin, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
    text = (done.stdout + done.stderr).strip()
    if name:
        steps.append({"name": name, "command": " ".join(command), "exit": done.returncode, "seconds": round(time.monotonic() - start, 1), "output": text.splitlines()})
    if check and done.returncode:
        raise RuntimeError(f"{' '.join(command)}: exit code {done.returncode}\n{text[-2000:]}")
    return done.stdout


def pods():
    """{name: (node, ready, restarts, is it being deleted)} for all copies of Isoko."""
    found = {}
    for p in json.loads(run("kubectl", "get", "pods", "-l", "app=isoko", "-o", "json", quiet=True) or '{"items": []}')["items"]:
        ready = any(c["type"] == "Ready" and c["status"] == "True" for c in p["status"].get("conditions", []))
        restarts = sum(c["restartCount"] for c in p["status"].get("containerStatuses", []))
        found[p["metadata"]["name"]] = (p["spec"].get("nodeName"), ready, restarts, "deletionTimestamp" in p["metadata"])
    return found


def node_ready(node):
    conditions = json.loads(run("kubectl", "get", "node", node, "-o", "json", quiet=True))["status"]["conditions"]
    return next(c["status"] for c in conditions if c["type"] == "Ready") == "True"


def listed():
    """How many copies get questions from the Service now."""
    slices = json.loads(run("kubectl", "get", "endpointslices", "-l", "kubernetes.io/service-name=isoko", "-o", "json", quiet=True))["items"]
    return sum(bool(e["conditions"].get("ready")) for s in slices for e in s["endpoints"] or [])


def watch(name, seen, until, limit):
    """Look twice a second. Write down each change of `seen()`, with the seconds since the start, until `until(value)`."""
    lines, last, start = [], object(), time.monotonic()
    while not a.dry_run and time.monotonic() - start < limit:
        value = seen()
        if value != last:
            lines.append([round(time.monotonic() - start, 1), value])
            last = value
        if until(value):
            break
        time.sleep(0.5)
    steps.append({"name": name, "timeline": lines, "finished": a.dry_run or bool(lines) and until(last)})
    print(f"  {name}: {lines}", flush=True)


class Asker(threading.Thread):
    """A farmer who asks five times a second, each time with a new connection, and waits at most 2 seconds."""

    def __init__(self):
        super().__init__(daemon=True)
        self.answers, self.go, self.start_time = [], True, time.monotonic()
        self.start()

    def run(self):
        while self.go:
            begin = time.monotonic()
            threading.Thread(target=self.ask, args=(round(begin - self.start_time, 1),), daemon=True).start()
            time.sleep(max(0, 0.2 - (time.monotonic() - begin)))

    def ask(self, second):
        try:
            with urllib.request.urlopen(URL, timeout=2) as reply:
                self.answers.append((second, reply.status == 200))
        except OSError:
            self.answers.append((second, False))

    def report(self, name):
        self.go = False
        time.sleep(2.5)
        bad = sorted(second for second, good in self.answers if not good)
        steps.append({"name": name, "asked": len(self.answers), "without_answer": len(bad), "first_and_last": [bad[0], bad[-1]] if bad else []})
        print(" ", steps[-1], flush=True)


def summary():
    now = pods()
    return {"ready": sum(p[1] and not p[3] for p in now.values()), "there": sum(not p[3] for p in now.values()), "restarts": sum(p[2] for p in now.values())}


def story():
    run("docker", "version", "--format", "{{.Server.Version}}", name="docker version")
    run("kind", "version", name="kind version")
    run("docker", "build", "-t", ISOKO, ".", name="build")
    run("docker", "system", "df", name="disk before")
    run("kind", "create", "cluster", "--config", "k8s/kind.yaml", "--image", NODE_IMAGE, "--wait", "180s", name="create cluster")
    run("kind", "load", "docker-image", ISOKO, "--name", "isoko", name="load image")
    run("kubectl", "version", name="kubectl version")
    run("kubectl", "get", "nodes", name="1 nodes")
    run("kubectl", "apply", "-f", "k8s/isoko.yaml", name="1 apply")
    run("kubectl", "rollout", "status", "deployment/isoko", "--timeout=180s", name="1 rollout")
    run("kubectl", "get", "pods", "-o", "wide", name="1 pods")
    run("curl", "-s", URL, name="1 question")
    run("kubectl", "apply", "-f", "k8s/isoko.yaml", name="1 apply again")

    # 2. A copy is deleted
    victim = next(iter(pods()), "<one of the pods>")
    asker = None if a.dry_run else Asker()
    run("kubectl", "delete", "pod", victim, "--wait=false", name="2 delete")
    watch("2 after the delete", summary, lambda v: v["ready"] == 3 and v["there"] == 3 and victim not in pods(), 90)
    if asker:
        asker.report("2 questions")
    run("kubectl", "get", "pods", "-o", "wide", name="2 pods")

    # 3. A copy hangs: the process is frozen, but it is still there
    victim, node = next(((name, p[0]) for name, p in pods().items() if not p[3]), ("<a pod>", "<its node>"))
    run("docker", "exec", node, "pkill", "-STOP", "-f", "uvicorn app:app", name="3 freeze")
    watch("3 after the freeze", lambda: {**summary(), "listed": listed()}, lambda v: v["restarts"] >= 1 and v["ready"] == 3, 180)
    run("kubectl", "get", "events", "--field-selector", f"involvedObject.name={victim}", "--sort-by=.lastTimestamp", name="3 events")

    # 4. A pod that asks for more than any node has
    big = {"apiVersion": "v1", "kind": "Pod", "metadata": {"name": "too-big"}, "spec": {"containers": [
        {"name": "isoko", "image": ISOKO, "resources": {"requests": {"memory": "900Gi"}}}]}}
    run("kubectl", "apply", "-f", "-", stdin=json.dumps(big), name="4 too big")
    if not a.dry_run:
        time.sleep(3)
    run("kubectl", "get", "pod", "too-big", name="4 pod")
    run("kubectl", "get", "events", "--field-selector", "involvedObject.name=too-big", "-o", "custom-columns=REASON:.reason,MESSAGE:.message", name="4 events")
    run("kubectl", "delete", "pod", "too-big", name="4 delete")

    # 5. A machine dies: we freeze the whole node, so it falls silent like a machine without power
    node = next((p[0] for p in pods().values()), "<a worker>")
    asker = None if a.dry_run else Asker()
    run("docker", "pause", node, name="5 the node falls silent")
    watch("5 after the silence", lambda: {"node_ready": node_ready(node), "listed": listed(), "copies_elsewhere_ready": sum(
        p[1] and p[0] != node and not p[3] for p in pods().values())}, lambda v: not v["node_ready"] and v["copies_elsewhere_ready"] == 3, 420)
    if asker:
        asker.report("5 questions")
    run("kubectl", "get", "nodes", name="5 nodes")
    run("kubectl", "get", "pods", "-o", "wide", name="5 pods")
    run("docker", "unpause", node, name="5 the node is back")
    watch("5 after the return", lambda: {"node_ready": node_ready(node), "pods": len(pods())}, lambda v: v["node_ready"] and v["pods"] == 3, 180)
    run("kubectl", "get", "pods", "-o", "wide", name="5 pods at the end")
    run("docker", "system", "df", name="disk after")
    run("docker", "stats", "--no-stream", "--format", "{{.Name}} {{.MemUsage}}", name="memory")


try:
    story()
finally:
    run("docker", "unpause", "isoko-worker", "isoko-worker2", "isoko-worker3", check=False)
    run("kind", "delete", "cluster", "--name", "isoko", name="delete cluster", check=False)
    shutil.rmtree(folder, ignore_errors=True)
    if a.out and not a.dry_run:
        text = json.dumps({"recorded": datetime.date.today().isoformat(), "node_image": NODE_IMAGE, "minutes": round((time.monotonic() - begun) / 60, 1), "steps": steps}, indent=1, ensure_ascii=False)
        a.out.write_text(text.replace(str(HERE).replace("\\", "\\\\"), "."), encoding="utf-8", newline="\n")
        print("written:", a.out)
