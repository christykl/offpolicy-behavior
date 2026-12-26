"""Copy an existing batch's result files here. Never submits work."""
import argparse
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
LOCAL = HERE.parents[1] / "results/step5"
# Validation already run during training at the lagged adapters' own checkpoints.
SAVED = [f"b0_qwen3_8b_s{seed}/val/{step}.jsonl" for seed in (1,2) for step in (30,40,50,80,90,100,130,140,150)]


def fetch(volume, batch):
    """Mirror step5/BATCH/ from the volume, without the generated text."""
    if not re.fullmatch(r"\d{8}-\d{6}-[a-f0-9]{8}",batch):
        raise ValueError("Invalid batch ID")

    def get(name):
        data=b"".join(volume.read_file(f"step5/{batch}/{name}"))
        obj=json.loads(data)
        path=LOCAL/batch/name
        path.parent.mkdir(exist_ok=True,parents=True)
        path.write_bytes(data)
        return obj

    record=get("manifest.json")
    for stage, part in record["stages"].items():
        print(stage,"jobs",len(part["jobs"]),"finished",len(part["summaries"]),"errors",part["errors"],flush=True)
        names={"pilot":("summary.json","scores.json","outcomes.json"),"score":("summary.json","scores.json"),
               "generate":("generation.json","outcomes.json")}[stage]
        for row in part["summaries"]:
            key="{}/s{seed}_{step}_{policy}".format("pilot" if stage=="pilot" else "main",**row)
            for name in names:
                get(f"{key}/{name}")
    return record


def fetch_saved(volume):
    sys.path.insert(0,str(HERE.parent/"diagnostics"))
    from fetch import download
    for name in SAVED:
        download(volume,name)


if __name__=="__main__":
    import modal
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("batch",nargs="?")
    p.add_argument("--saved",action="store_true",help="Also copy the saved validation files used for the lagged samplers")
    args=p.parse_args()
    volume=modal.Volume.from_name("offpolicy-step1",create_if_missing=False)
    if args.saved:
        fetch_saved(volume)
    if args.batch:
        fetch(volume,args.batch)
