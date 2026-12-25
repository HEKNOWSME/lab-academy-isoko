# Isoko

*Isoko* means "market" in Kinyarwanda. It is the price board of a union of farmers' cooperatives in Rwanda: market
agents report what food costs, and farmers and traders ask before they sell. It is the product of the course
**Cloud and DevOps Labs for AI Engineers** (`courses/cloud-devops-labs`): the learner runs it, secures it, watches it,
pays for it and repairs it, from one process on one server to Kubernetes and an AI model.

```text
$ python isoko_core.py check prices.csv
{"prices": 26627, "markets": 37, "items": 22, "first": "2020-01", "last": "2026-08"}
$ echo $?
0
```

A missing file gives `isoko: cannot load prices: [Errno 2] No such file or directory: 'missing.csv'` and exit code 1.

## Run it

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
pytest -q                          # 44 passed; skipped: 3 that need PostgreSQL (see below), 1 that needs boto3
ISOKO_DATA=prices.csv uvicorn app:app --host 127.0.0.1 --port 8000 --no-access-log
curl -s "http://127.0.0.1:8000/prices?market=Kabuga&item=Beans%20(dry)"
```

On a server only `requirements.txt` is needed (FastAPI, uvicorn and, for the reports, psycopg, pinned). Every request writes one JSON line to
standard output; a process manager such as systemd keeps those lines in its journal. These lines were written by Isoko
1.0.1 during the recording on 24 December 2026:

```text
{"time": "2026-12-24T12:32:58.015Z", "level": "info", "event": "started", "version": "1.0.1", "prices": 26627, "markets": 37, "items": 22, "first": "2020-01", "last": "2026-08"}
{"time": "2026-12-24T12:32:58.369Z", "level": "info", "event": "request", "id": "5233f088b138", "method": "GET", "path": "/prices", "query": "market=Mubuga&item=Maize%20flour", "status": 200, "ms": 1.38, "client": "127.0.0.1"}
```

## What it answers

| Address | Answer |
|---|---|
| `GET /healthz` | `{"status": "ok", "version": "1.1.0"}`, after one read from the database |
| `GET /markets` | every market with its province, district, number of foods, first and last month |
| `GET /items` | every food with its unit, number of markets and last month |
| `GET /prices?market=…&item=…` | the latest price, the price before it and the change in %, and the cheapest and dearest market of that month |
| `GET /compare?item=…[&month=YYYY-MM]` | one food in every market of one month (the latest when none is given), cheapest first |

Names ignore capital letters. An unknown name gives `404` with the names that are close (`kabuuga` → `Kabuga`, `Mubuga`);
an unknown address gives `404` with the addresses that exist; a missing name or a wrong month gives `400` that says what
is expected; another method gives `405` with `Allow: GET`; a lost database gives `503` and the process lives on; a bug
gives `500` with the request id, so the log line can be found. Every answer carries `x-request-id` and
`x-isoko-version`.

With `reports.py` (version 1.1.0) there is one address more: `POST /reports` keeps a price that an agent sends in
PostgreSQL and answers `201`; when the database is down it answers `503`, and the prices still answer.

## In containers

```bash
docker build -t isoko .                          # the image that runs Isoko: 146 MB of files, a user without rights
docker build --target test -t isoko-test .       # the same base with the tests run inside it, never shipped
echo "DB_PASSWORD=$(openssl rand -hex 16)" > .env  # never in git
docker compose up -d --build                     # Isoko 1.1 with PostgreSQL 17, a named volume and health checks
```

The three tests of `reports.py` need a PostgreSQL that may be emptied: `ISOKO_TEST_DATABASE_URL=postgresql://… pytest -q`
(27 passed on 25 December 2026).

## Pipeline and releases (Labs 5 and 6)

```bash
python pipeline.py check syntax tests            # the pipeline on a laptop; without names it also builds the image
ISOKO_DATA=prices.csv uvicorn app:app --port 8251 --no-access-log        # the version that runs now
ISOKO_DATA=prices.csv uvicorn no_lock:app --port 8252 --no-access-log    # the new version, with the bug of 1.0.0
python canary.py 5                               # a proxy on 8250: 5 % of the questions to the new version, stops by itself
python farmers.py 40 60                          # 40 questions a second for 60 seconds
```

`.github/workflows/isoko.yml` is the same pipeline for GitHub Actions. Here, in a subfolder of a repository, GitHub never runs
it. On 25 December 2026 it ran five times in a private test repository: all four jobs
green on `main` (86 and 89 s), red with the rest skipped for a bad pull request, and an older run cancelled by a newer one.

## Identity, networks and signed links (Labs 7 and 8)

```bash
pip install "moto[server]==5.2.7" boto3==1.45.8  # a pretend cloud, about 300 MB; not needed by Isoko itself
moto_server -H 127.0.0.1 -p 8300                 # leave it running
python rights.py                                 # needs cloud_rights.json from the course data beside it
python gate.py                                   # a second terminal: the door on 8301 that checks signed links
python photos.py put 2026/12-23-board-1.jpg 900  # a link for one photo; then: curl -T board.jpg "<link>"
python network_check.py --mistake                # needs isoko_network.json from the course data; exit code 1 for an open door
```

There is no real account behind it. `cloud.py` ignores the AWS settings of the computer, uses made-up keys, and stops every request
that wants to go to another address than 127.0.0.1. moto is not the real cloud: it accepts every signed link, does not enforce
Block Public Access, and gets some policies wrong (`tools/compare_policies.py` shows which).

## A function, and the bill (Labs 9 and 10)

```bash
python function_host.py 10                       # a small home for functions on 8350; an instance ends after 10 s without work
python crowd.py 6                                # a second terminal: six questions at the same moment
moto_server -H 127.0.0.1 -p 8300                 # Lab 10: a fresh pretend cloud (moto, see above)
python waste_check.py                            # needs cloud_prices.json from the course data; exit code 1 when it finds something
python budget.py                                 # needs bill_2026-11.csv from the course data
```

`function_host.py` is not a cloud: a cold start here is a new process on your own computer. It speaks a small part of the public
Lambda runtime API, so `function.py` keeps the same form there. The bill is invented; the prices in it are AWS's public list
prices for Cape Town, read on 25 December 2026.

## Infrastructure as code, and Kubernetes (Labs 11 and 12)

```bash
cd infra                                         # OpenTofu 1.13 or newer (tofu); a folder server/ plays the servers, no cloud
export TF_VAR_database_password=made-up-7431
tofu init && tofu plan -concise -out=plan.bin
tofu show -json plan.bin > plan.json && python ../plan_check.py plan.json     # exit code 1: a person must look at it
tofu apply -concise plan.bin && rm plan.json     # the plan and the state hold the password in plain text: never in git
```

```bash
docker build -t isoko:1.1.0 .                    # Lab 12 needs Docker, kind 0.33 and kubectl, and about 15 GB of free space
kind create cluster --config k8s/kind.yaml && kind load docker-image isoko:1.1.0 --name isoko
kubectl apply -f k8s/isoko.yaml                  # three copies on three workers; http://127.0.0.1:8360
kind delete cluster --name isoko
```

`python tools/record_cluster.py <recording.json>` plays the whole part and writes down what happens. It ran on 25 December 2026 on a
GitHub machine (Ubuntu, 2 processors, 8 GB of memory) in under 5 minutes. The cluster needs about 5 GB inside Docker: have 15 GB free.

## Files

| File | What it is |
|---|---|
| `isoko_core.py` | The service without a web framework, standard library only. The course copies it as `data/isoko_kit.py`, so the labs run the same code in the browser (Pyodide). |
| `app.py` | The same answers over HTTP with FastAPI. Lab 1 shows this file in full: keep the two identical. |
| `reports.py` | Isoko 1.1: agents' reports in PostgreSQL, with retries at the start. The course copies it as `data/reports.py`: keep the two identical. |
| `test_reports.py` | 3 tests of `reports.py` with the real server and a real PostgreSQL; skipped without `ISOKO_TEST_DATABASE_URL`. |
| `Dockerfile`, `.dockerignore`, `compose.yaml` | The image (base pinned by its digest) and the two services. Labs 3 and 4 show these files: keep them identical. |
| `pipeline.py` | The pipeline as a small program: jobs with `needs`, in threads, exit code 1 when one is red. Lab 5 shows this file: keep the two identical. |
| `.github/workflows/isoko.yml` | The pipeline for GitHub Actions: test, build once, staging and production by digest. Lab 5 shows this file. |
| `no_lock.py`, `canary.py`, `farmers.py` | Lab 6's laptop part: Isoko without its lock, a proxy with a stop rule, and the load. Lab 6 shows these files. |
| `test_isoko.py` | The course copies it as `data/test_isoko.py`: keep the two identical. 24 tests: the core on the real price file, the HTTP answers, exit codes, and 8 threads at once (no 5xx, every log line whole). |
| `cloud.py`, `rights.py` | Lab 7's laptop part: the fence around boto3, and the story of the lost key on moto. Lab 7 shows both files. |
| `policy.py`, `signed.py`, `network.py` | The policy evaluator, AWS Signature Version 4 for links, and the walk through a network; standard library only. The course copies them as `data/…`: keep them identical. |
| `gate.py`, `photos.py`, `network_check.py` | Lab 8's laptop part: the door that checks signed links, the server that makes them, and the search for open doors. Lab 8 shows these files. |
| `function.py`, `runtime.py`, `function_host.py`, `crowd.py` | Lab 9's laptop part: Isoko as a function, the program inside an instance, the small provider, and several questions at once. Lab 9 shows these files. |
| `waste_check.py`, `budget.py` | Lab 10's laptop part: the search for things that cost money and do nothing, and a budget with three alarms. Lab 10 shows these files. |
| `infra/`, `plan_check.py` | Lab 11's laptop part: Isoko twice (production, staging) from one OpenTofu module, and the check of a plan. Lab 11 shows these files. |
| `infra.py`, `cluster.py` | A planner in small, and simulations of a cluster with the default numbers of Kubernetes; standard library only. The course copies them as `data/…`: keep them identical. `cluster.py` reads `k8s_facts.json` from the folder where it runs. |
| `k8s/` | Lab 12's laptop part: a kind cluster of four containers, and Isoko's Deployment and Service. Lab 12 shows these files. |
| `test_infra.py` | 8 tests of `infra.py`, `plan_check.py` and `cluster.py`; two are skipped without the course data. |
| `test_function.py` | 3 tests of the function and its host; the last one needs the free ports 8350 to 8352. |
| `test_cloud.py` | 10 tests of these files. One compares our signature with boto3 and is skipped without it. |
| `prices.csv` | WFP, *Rwanda - Food Prices* (HDX), CC BY-IGO 3.0: retail prices from January 2020 to August 2026. Same file as the course data. |
| `logs/1.0.0`, `logs/1.0.1` | Isoko's own log and the clients' log of the same busy morning, recorded with `tools/replay.py`. |
| `tools/replay.py` | Starts Isoko with uvicorn on 127.0.0.1:8217, sends 2,400 requests from 4 threads, kills it by force in the middle, starts it again and stops it. About a minute and a half. |
| `tools/build_data.py` | Builds every data file of the course from the downloads (kept outside the repository) and from `logs/`. |
| `tools/record_certs.py` | Records the certificate chains of public HTTPS servers: names, issuers and dates, no keys. |
| `tools/record_containers.py` | Records what Labs 3 and 4 show: builds, layers, starts, kills, restores, and the Ubuntu commands of Labs 1 and 2. It removes only what it made. About 25 minutes with Docker. |
| `tools/container_data.py` | Turns that recording into `image_builds.json`, `image_layers.json` and `compose_runs.json`. |
| `tools/record_pipelines.py` | Reads 8 runs of FastAPI's public test pipeline from GitHub's API, without a login; keeps jobs, steps and times, nothing about people. |
| `tools/time_steps.py` | Times Isoko's own pipeline steps: check, venv, install without and with a cache, tests, and the tests with a broken `/compare`. |
| `tools/record_flaky.py` | Runs a small thread test 1,000 times without and with the lock of 1.0.1. |
| `tools/record_load.py` | Isoko without its lock at a chosen load: counts 5xx answers and answers that differ from the right one. |
| `tools/wrong_answers.py` | Shows that the missing lock also gives wrong prices with status 200, with examples. |
| `tools/delivery_data.py` | Turns these recordings into `pipeline_runs.json`, `isoko_steps.json` and `release_runs.json`. |
| `tools/record_cloud.py` | Lab 7: lets Isoko's five cloud programs work against moto through an invented calendar, writes down every call, plays the later ones again with small policies, and tries seven ways to lose a backup. |
| `tools/make_photos.py` | Lab 8: six small invented photos with EXIF notes (needs Pillow). |
| `tools/record_storage.py` | Lab 8: signed links from boto3, what moto does with them, and what a public bucket gives to a stranger. |
| `tools/cloud_data.py` | Turns these recordings and AWS's lists into the five data files of Labs 7 and 8. |
| `tools/compare_policies.py` | Asks `policy.py` and moto's own evaluator the same 5,984 questions, and four special cases. |
| `tools/read_trace.py` | Lab 9: reads one day of the Azure Functions Trace 2019 while it downloads, and keeps the services that have only web calls. |
| `tools/read_prices.py` | Labs 9 and 10: AWS's public price lists for one region, without an account, as `prices.json`. |
| `tools/time_cold_start.py` | Lab 9: times each step of a cold start on this computer. |
| `tools/compute_data.py` | Turns these recordings into the six data files of Labs 9 and 10, and writes Isoko's invented November bill. |
| `tools/infra_data.py` | Lab 11: writes Isoko's invented cloud as code, state and real things, and 16 invented changes by hand; copies the OpenTofu recording. |
| `tools/record_tofu.py` | Lab 11: plays the laptop part with a real `tofu` in a temporary folder and writes down plans, exit codes and the state. |
| `tools/cluster_data.py` | Lab 12: the default numbers of Kubernetes with their pages, the invented nodes and silences, and later the recording. |
| `tools/record_cluster.py` | Lab 12: plays the laptop part on a real kind cluster: a deleted copy, a frozen one, one that is too big, a silent node. Not run yet. |
| `tools/lock.py` | Lab 2's laptop script: DNS, then TCP, then TLS, with the standard library. |

## Version 1.0.1

The recording of 1.0.0 (`logs/1.0.0`, the log of Lab 1) found two bugs that nobody planned. A server answers several
requests at once, in several threads, and 1.0.0 let them share one SQLite connection without a lock: a few answers came
back as 500 and 503 ("bad parameter or other API misuse"). And `print()` from several threads glued two log lines into
one and left empty lines. Version 1.0.1 puts one lock around the database and writes each log line in one locked call.
The same morning replayed with 1.0.1 (`logs/1.0.1`) has no 5xx answer and no broken line.

## Version 1.1.0

The core is the same. New is `reports.py` with `POST /reports` (Lab 4). The logs of Labs 1 and 2 were recorded with 1.0.0 and
1.0.1 and stay as they are.

## Rebuild the course data

```bash
python tools/replay.py                                   # only to record a new log: writes logs/<version>/
python -I tools/record_certs.py certificates.json www.python.org pypi.org github.com www.wikipedia.org letsencrypt.org example.com docs.python.org www.kernel.org
python -I tools/build_data.py "<downloads>/analytics/cloud" ../../courses/cloud-devops-labs/data
```

`build_data.py` reads, each in its own folder under the downloads folder: `wfp/wfp_food_prices_rwa.csv` (HDX dataset
`wfp-food-prices-for-rwanda`), `secrepo/access.log.2026-11-15.gz` to `…-21.gz` (SecRepo, `www.secrepo.com/self.logs`, CC BY 4.0),
`google/common-crawlers.json` (Google, CC BY 4.0) and `certs/certificates.json` (the output of `record_certs.py`).
A new recording or a new certificate list changes the numbers in Lab 1 and Lab 2: measure the lessons again after it.
