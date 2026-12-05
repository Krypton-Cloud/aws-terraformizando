"""Terraform falso para testes: registra as chamadas e simula as saídas, sem rede nem AWS."""

import json
import os
import re
import shutil
import sys
from pathlib import Path

FIXTURE = Path(__file__).with_name("generated_tier1.tf")
args = sys.argv[1:]
log = os.environ.get("FAKE_TF_LOG")
if log:
    with open(log, "a") as fh:
        fh.write(json.dumps({"args": args, "profile": os.environ.get("AWS_PROFILE"), "cwd": os.getcwd()}) + "\n")

sub = args[0] if args else ""
if sub == "version":
    print(json.dumps({"terraform_version": "1.17.2"}))
elif sub == "plan":
    gen = next((a.split("=", 1)[1] for a in args if a.startswith("-generate-config-out=")), None)
    if gen:
        shutil.copy(FIXTURE, gen)
    out = next((a.split("=", 1)[1] for a in args if a.startswith("-out=")), None)
    if out:
        Path(out).write_text("plan")
elif sub == "validate" and "-json" in args:
    print(json.dumps({"valid": True, "diagnostics": []}))
elif sub == "show":
    imports = Path("imports.tf").read_text()
    addresses = re.findall(r"to = (\S+)", imports)
    changes = [{"address": a, "change": {"actions": ["no-op"], "importing": {"id": "x"}}} for a in addresses]
    print(json.dumps({"resource_changes": changes}))
sys.exit(0)
