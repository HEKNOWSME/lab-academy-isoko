"""
Lab 12: writes k8s_facts.json (rules and default numbers of Kubernetes, each with its page), the small cluster and the node log.

    python tools/cluster_data.py <course data folder> [<recording of record_cluster.py>]

The numbers were read on 25 December 2026, when Kubernetes 1.38.0 was the newest version. The nodes, the pods and the list of
silent nodes are invented for the lab. With a recording, its steps are copied to cluster_runs.json.
"""
import json
import shutil
import sys
from pathlib import Path

out = Path(sys.argv[1])
DOCS = "https://kubernetes.io/docs/"
PROBES, LIFE = DOCS + "concepts/workloads/pods/probes/", DOCS + "concepts/workloads/pods/pod-lifecycle/"
defaults = {
    "heartbeat_seconds": (10, DOCS + "reference/node/node-status/", "a node renews its Lease object every 10 seconds"),
    "node_monitor_grace_seconds": (50, DOCS + "reference/node/node-status/", "node-monitor-grace-period: silent for so long, and the node counts as not ready"),
    "toleration_seconds": (300, DOCS + "concepts/scheduling-eviction/taint-and-toleration/", "tolerationSeconds that Kubernetes adds by itself for not-ready and unreachable"),
    "unhealthy_zone_threshold": (0.55, DOCS + "concepts/architecture/nodes/", "at least this part of the nodes is gone, and the cluster has 50 nodes or fewer: evictions stop"),
    "probe_period_seconds": (10, PROBES, "periodSeconds"),
    "probe_timeout_seconds": (1, PROBES, "timeoutSeconds"),
    "probe_failure_threshold": (3, PROBES, "failureThreshold"),
    "backoff_first_seconds": (10, LIFE, "the first restart comes at once, the next ones after 10, 20, 40 ... seconds"),
    "backoff_cap_seconds": (300, LIFE, "the longest wait between two restarts"),
    "backoff_reset_seconds": (600, LIFE, "10 minutes without a problem, and the waits begin again from the start"),
    "termination_grace_seconds": (30, LIFE, "terminationGracePeriodSeconds: time between the polite stop and the hard one"),
}
nodes = {f"node-{n}": {"cpu": 1930, "memory": 1436} for n in (1, 2, 3)}
pods = [{"app": "system", "node": f"node-{n}", "cpu": 200, "memory": 200} for n in (1, 2, 3)] + [
    {"app": "database", "node": "node-1", "cpu": 500, "memory": 512},
    {"app": "photos", "node": "node-2", "cpu": 300, "memory": 400},
    {"app": "import", "node": "node-2", "cpu": 300, "memory": 300}]
silent = [20, 25, 35, 40, 45, 55, 70, 75, 90, 110, 130, 150, 180, 240, 290, 400, 700, 1500, None, None]
facts = {
    "read": "2026-12-25", "newest_version": "1.38.0",
    "defaults": {name: {"value": value, "page": page, "what": what} for name, (value, page, what) in defaults.items()},
    "node_room": "2,048 MB minus 25 % and 100 MB, and 2,000 thousandths of a processor minus 70: what Google Kubernetes Engine reserves on such a node (docs.cloud.google.com/kubernetes-engine/docs/concepts/plan-node-sizes)",
    "control_plane_hour": {"AWS EKS": 0.10, "AWS EKS, old Kubernetes version": 0.60, "Google GKE": 0.10},
    "control_plane_pages": "https://aws.amazon.com/eks/pricing/ and https://cloud.google.com/kubernetes-engine/pricing (Google gives 74.40 dollars a month back for one cluster)",
    "invented": "nodes, pods and silent_seconds are invented for the lab",
    "nodes": nodes, "pods": pods, "isoko": {"app": "isoko", "cpu": 250, "memory": 256},
    "silent_seconds": silent,
}
(out / "k8s_facts.json").write_text(json.dumps(facts, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
print("k8s_facts.json", (out / "k8s_facts.json").stat().st_size)
if len(sys.argv) > 2:
    shutil.copyfile(sys.argv[2], out / "cluster_runs.json")
    print("cluster_runs.json", (out / "cluster_runs.json").stat().st_size)
