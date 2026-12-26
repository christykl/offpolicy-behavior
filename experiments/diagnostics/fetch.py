"""Read selected rollout logs from the existing Modal volume. No remote compute or writes."""
import argparse
from pathlib import Path
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[2] / "results" / "diagnostics" / "runs"


def files():
    for seed in (2, 1):
        run = f"b0_qwen3_8b_s{seed}"
        for step in (0, 50, 100, 150, 200, 300, 400):
            yield f"{run}/val/{step}.jsonl"
    plans = {
        "a3_stale8_tis": range(21, 61),
        "a3_stale16_mis": range(21, 37),
        "a3_stale16_tis": range(21, 37),
        "b0_qwen3_8b": [base + i for base in (0, 50, 100, 150, 200, 300, 390) for i in range(1, 9)],
    }
    for arm, steps in plans.items():
        for step in steps:
            for seed in (1, 2):
                run = f"{arm}_s{seed}"
                yield f"{run}/rollouts/{step}.jsonl"
                yield f"{run}/rollouts_tokens/{step}.npz"


def download(volume, name):
    path = ROOT / name
    if path.is_file() and path.stat().st_size:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        try:
            for chunk in volume.read_file("runs/" + name):
                tmp.write(chunk)
            if not tmp.tell():
                raise ValueError(f"Empty download: {name}")
            tmp.close()
            Path(tmp.name).replace(path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
    print(name, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="Print planned files offline")
    parser.add_argument("--val-only", action="store_true", help="Only the 14 validation files")
    args = parser.parse_args()
    if not args.list:
        import modal
        volume = modal.Volume.from_name("offpolicy-step1", create_if_missing=False)
    for name in files():
        if args.val_only and "/val/" not in name:
            continue
        if args.list:
            print(name)
        else:
            download(volume, name)
