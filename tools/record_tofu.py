"""
Lab 11: play the whole laptop part with OpenTofu and write down what it says.

    python tools/record_tofu.py <tofu or its path> <recording.json>

It copies infra/ to a new temporary folder and works only there. `tofu init` downloads one provider (hashicorp/local 2.9.1,
about 7 MB). No cloud, no account: the password is made up. Paths of this computer and long ids are not kept.
"""
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
TOFU, OUT = shutil.which(sys.argv[1]) or sys.argv[1], Path(sys.argv[2])
PASSWORD = "made-up-7431"
work = Path(tempfile.mkdtemp(prefix="claudios-test-tofu-")) / "infra"
shutil.copytree(HERE / "infra", work, ignore=shutil.ignore_patterns(".terraform*", "*.tfstate*", "server", "plan.*"))
env = {k: v for k, v in os.environ.items() if not k.startswith(("TF_", "AWS_"))}
env.update(TF_VAR_database_password=PASSWORD, CHECKPOINT_DISABLE="1", NO_COLOR="1")
steps = []


def tofu(*args, name=None, say=None):
    """Run one command. With a name, its output goes into the recording."""
    plain = [args[0], *(["-no-color"] if args[0] != "show" else []), *args[1:]]
    done = subprocess.run([TOFU, *plain], cwd=work, env=env, capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL)
    if name:
        steps.append({"name": name, "command": say or "tofu " + " ".join(args), "exit": done.returncode,
                      "output": (done.stdout + done.stderr).replace(str(work), ".").strip().splitlines()})
    return done


def check(name):
    """Save the plan, turn it into JSON and let plan_check.py read it."""
    tofu("plan", "-concise", "-out=plan.bin", name=f"{name}: plan")
    (work / "plan.json").write_text(tofu("show", "-json", "plan.bin").stdout, encoding="utf-8")
    done = subprocess.run([sys.executable, str(HERE / "plan_check.py"), "plan.json"], cwd=work, capture_output=True, text=True, encoding="utf-8")
    steps.append({"name": f"{name}: check", "command": "python plan_check.py plan.json", "exit": done.returncode, "output": done.stdout.splitlines()})


def edit(file, old, new):
    path = work / file
    text = path.read_text(encoding="utf-8")
    assert old in text, (file, old)
    path.write_text(text.replace(old, new), encoding="utf-8", newline="\n")        # other line ends would be a change too


def ids():
    state = json.loads((work / "terraform.tfstate").read_text(encoding="utf-8"))
    return {f"{r.get('module', 'root')}.{r['type']}.{r['name']}": r["instances"][0]["attributes"]["id"] for r in state["resources"]}


# 1. The first time, and the second
tofu("init", name="init")
tofu("plan", "-concise", name="first plan")
tofu("apply", "-concise", "-auto-approve", name="first apply")
tofu("plan", "-concise", "-detailed-exitcode", name="second plan")
first_state = json.loads((work / "terraform.tfstate").read_text(encoding="utf-8"))

# 2. Somebody opens the database by hand
edit("server/production/firewall.json", "10.30.10.0/24", "0.0.0.0/0")
tofu("plan", "-concise", "-detailed-exitcode", name="drift: plan")
tofu("plan", "-concise", "-refresh-only", name="drift: refresh-only")
tofu("apply", "-concise", "-auto-approve", name="drift: apply")
repaired = json.loads((work / "server/production/firewall.json").read_text(encoding="utf-8"))

# 3. A larger machine: a change in place, checked, and applied as it was read
edit("main.tf", '"t4g.small"', '"t4g.medium"')
check("larger")
shutil.copy(work / "plan.bin", work / "monday.bin")
secrets = {"terraform.tfstate": (work / "terraform.tfstate").read_text(encoding="utf-8").count(PASSWORD),
           "plan.json": (work / "plan.json").read_text(encoding="utf-8").count(PASSWORD),
           "what `tofu plan` shows": "\n".join(steps[-2]["output"]).count(PASSWORD)}
tofu("apply", "-concise", "plan.bin", name="larger: apply")
tofu("apply", "-concise", "monday.bin", name="larger: the same plan again")

# 4. The database: encrypted, then only renamed, then renamed with `moved`
edit("main.tf", '"t4g.medium"\n', '"t4g.medium"\n  encrypted         = true\n')
tofu("plan", "-concise", name="encrypted: plan")
edit("main.tf", "  encrypted         = true\n", "")
edit("isoko/main.tf", '"terraform_data" "database"', '"terraform_data" "prices_database"')
check("renamed")
with open(work / "isoko/main.tf", "a", encoding="utf-8", newline="\n") as f:
    f.write("\nmoved {\n  from = terraform_data.database\n  to   = terraform_data.prices_database\n}\n")
check("moved")
shutil.copy(HERE / "infra/isoko/main.tf", work / "isoko/main.tf")

# 5. A new disk that nobody put a name on, and a firewall with one rule too many
with open(work / "main.tf", "a", encoding="utf-8", newline="\n") as f:
    f.write('\nresource "terraform_data" "import_try_disk" {\n  input = { gigabytes = 100 }\n}\n')
edit("isoko/main.tf", '{ port = 5432, from = "10.30.10.0/24" },', '{ port = 5432, from = "10.30.10.0/24" },\n    { port = 5432, from = "0.0.0.0/0" },')
check("careless")
shutil.copy(HERE / "infra/main.tf", work / "main.tf")
shutil.copy(HERE / "infra/isoko/main.tf", work / "isoko/main.tf")
edit("main.tf", '"t4g.small"', '"t4g.medium"')

# 6. Two people at the same time: the first one still waits at the question "Do you want to perform these actions?"
edit("server/staging/firewall.json", "443", "444")
waiting = subprocess.Popen([TOFU, "apply", "-no-color", "-concise"], cwd=work, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
seen = b""
while b"Enter a value" not in seen and waiting.poll() is None:
    seen += waiting.stdout.read(1)
tofu("apply", "-concise", "-auto-approve", name="two at once")
waiting.communicate(b"yes\n", timeout=60)

# 7. The state is lost
before = ids()
shutil.move(work / "terraform.tfstate", work / "kept.tfstate")
for old in work.glob("terraform.tfstate.backup"):
    old.unlink()
tofu("plan", "-concise", name="lost: plan")
tofu("apply", "-concise", "-auto-approve", name="lost: apply")
after = ids()
second = sorted(name for name in before if before[name] != after[name])
shutil.move(work / "kept.tfstate", work / "terraform.tfstate")
tofu("plan", "-concise", "-detailed-exitcode", name="lost: the copy is back")

# 8. A state that only we can read
with open(work / "main.tf", "a", encoding="utf-8", newline="\n") as f:
    f.write('''
variable "state_passphrase" {
  type      = string
  sensitive = true
}

terraform {
  encryption {
    key_provider "pbkdf2" "ours" {
      passphrase = var.state_passphrase
    }
    method "aes_gcm" "ours" {
      keys = key_provider.pbkdf2.ours
    }
    method "unencrypted" "before" {}
    state {
      method = method.aes_gcm.ours
      fallback {
        method = method.unencrypted.before
      }
    }
  }
}
''')
env["TF_VAR_state_passphrase"] = "a-made-up-passphrase-of-the-lab"
tofu("apply", "-concise", "-auto-approve", name="encrypted state: apply")
text = (work / "terraform.tfstate").read_text(encoding="utf-8")
secrets["terraform.tfstate, encrypted"] = text.count(PASSWORD)
state_keys = sorted(json.loads(text))

for step in steps:                                      # nothing of this computer, and no 8-line hashes
    step["output"] = [re.sub(r"(?i)Who:\s+\S+", "Who:       somebody@laptop", re.sub(r"[A-Za-z]:[\\/]\S*claudios-test-tofu-\S*", ".", line)) for line in step["output"]]
version = subprocess.run([TOFU, "version", "-json"], capture_output=True, text=True, env=env, cwd=work).stdout
OUT.write_text(json.dumps({
    "recorded": datetime.date.today().isoformat(), "tofu": json.loads(version)["terraform_version"], "provider": "hashicorp/local 2.9.1",
    "steps": steps, "state": first_state, "repaired": repaired, "secrets": secrets, "second_things": second, "encrypted_state_keys": state_keys,
}, indent=1), encoding="utf-8", newline="\n")
shutil.rmtree(work.parent, ignore_errors=True)
for step in steps:
    print(f"{step['exit']}  {step['name']:<30} {next((x for x in reversed(step['output']) if x.startswith(('Plan:', 'No changes', 'Apply complete', 'Error', '│ Error')) or 'to talk' in x), '')}")
print(secrets, second, state_keys)
