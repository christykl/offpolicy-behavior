"""Process available complete pairs incrementally, including while fetch.py is running."""
from pathlib import Path
import argparse
import time
import pandas as pd
from events import OUT, tokenizer
from fetch import files
from probe import train_batch, summarize


def run(watch):
    models = {}
    expected = [n for n in files() if n.endswith(".jsonl") and "/rollouts/" in n]
    until = time.monotonic() + watch
    seen = set()
    while True:
        changed = set()
        for name in expected:
            if name in seen:
                continue
            path = OUT / "runs" / name
            run = path.parents[1].name
            cache = OUT / "cache" / run / (path.stem + ".csv")
            if not path.exists():
                continue
            npz = path.parents[1] / "rollouts_tokens" / (path.stem + ".npz")
            if not npz.exists():
                continue
            mtime = max(f.stat().st_mtime for f in (path, npz, Path(__file__),
                        Path(__file__).with_name("events.py"), Path(__file__).with_name("probe.py")))
            if not cache.exists() or cache.stat().st_mtime < mtime:
                model = "Qwen3-8B" if run.startswith("b0_") else "Qwen2.5-3B-Instruct"
                if model not in models:
                    models[model] = tokenizer(model)
                events = pd.DataFrame(train_batch(path, models[model], 8))
                if events.empty:
                    raise ValueError(f"No markers in {path}")
                events["step"] = int(path.stem)
                cache.parent.mkdir(exist_ok=True, parents=True)
                events.to_csv(cache.with_suffix(".tmp"), index=False)
                cache.with_suffix(".tmp").replace(cache)
            changed.add(run)
            seen.add(name)
        for run in sorted(changed):
            parts = sorted((OUT / "cache" / run).glob("*.csv"))
            df = pd.concat([pd.read_csv(f) for f in parts], ignore_index=True)
            df.to_csv(OUT / f"{run}_events.csv", index=False)
            summarize(df, True).to_csv(OUT / f"{run}_summary.csv", index=False)
            print(run, len(parts), "batches", len(df), "events", flush=True)
        print(f"Processed {len(seen)}/{len(expected)} training batches", flush=True)
        if time.monotonic() >= until or len(seen) == len(expected):
            return
        time.sleep(10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--watch", type=int, default=0, help="Poll for new downloads for this many seconds")
    run(parser.parse_args().watch)
