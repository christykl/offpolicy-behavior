"""Three-design replication using the pilot's sampler, updates and replays."""
import json
import random
import time

import torch

import rl
from rl import train

PILOT = "20261229-091438-dbeef37c"
DESIGNS = ("original", "paired", "pooled")
STREAMS = range(1, 9)
LIMIT = 5280  # Leave two minutes for final writes before Modal's timeout.


def schedule(seed, stream):
    """Map pilot IDs to the expanded table, where 2*i and 2*i+1 are a pair."""
    rows = rl.examples()
    key = 100*seed + stream
    original, draws = rl.schedule(rows, key)
    rng = random.Random(52000 + key)
    single, paired = [], []
    for batch in original:
        single.append([2*i + rows[i]["express"] for i in batch])
        chosen = []
        for pos in (0, 1):
            chosen.extend(rng.sample([i for i in batch if rows[i]["express"] == pos], 8))
        rng.shuffle(chosen)
        paired.append([2*i + pos for i in chosen for pos in (0, 1)])
    return dict(seed=key, original=single, paired=paired, uniforms=draws.tolist())


def pooled_mean(panel):
    p = torch.tensor(panel["p_express"], dtype=torch.double)
    return p.logit().reshape(-1,2).mean(1).sigmoid().mean().item()


def run_pair(model, params, initial, data, batches, draws, evaluate, guard):
    pair = {}
    for arm in ("is", "mis"):
        guard()
        pair[arm] = rl.run_arm(model, params, initial, data, batches, draws, arm, evaluate, guard)
    ref = pair["is"]
    assert ref["evaluations"]["0"] == pair["mis"]["evaluations"]["0"]
    for a, b in zip(ref["steps"][:rl.PERIOD], pair["mis"]["steps"][:rl.PERIOD]):
        assert a["q"] == b["q"] and a["counts"] == b["counts"]
    for t in ("16", "32"):
        trials = ref["replays"][t]["trials"]
        assert set(trials) == set(rl.ARMS)
        for arm in ("stale", "tis", "mis"):
            assert trials[arm]["step"]["counts"] == trials["is"]["step"]["counts"]
    return pair


def run(out, commit, start, source):
    import peft, transformers
    torch.set_num_threads(4)
    prior = json.loads((out.parent/PILOT/"manifest.json").read_text())
    assert prior["status"] == "complete" and prior["source"] == rl.SOURCE
    folders = [f"s{s}_p{pct}_e2" for pct in (1,10) for s in (1,2)]
    state = dict(status="running", experiment="replication", pilot=PILOT,
                 source=rl.SOURCE, model=train.MODEL, revision=train.REVISION,
                 torch=str(torch.__version__), gpu=torch.cuda.get_device_name(),
                 peft=peft.__version__, transformers=transformers.__version__,
                 lr=rl.LR, steps=rl.STEPS, period=rl.PERIOD, group=rl.GROUP, batch=rl.BATCH,
                 bonus=.25, methods=["is","mis"], designs=DESIGNS, streams=list(STREAMS),
                 digests={}, schedules=[], results={}, expected_pairs=96)

    def save():
        state["elapsed_seconds"] = time.monotonic()-start
        train.write(out/"manifest.json",state)
        commit()

    def guard():
        if time.monotonic()-start >= LIMIT:
            raise TimeoutError("Reached replication time guard")

    save()
    rows = rl.examples(both=True)
    model, params, data, evaluate = rl.prepare(out,source,rows,folders)
    adapters = {}
    for name in folders:
        digest = rl.load_adapter(model,source/name)
        if digest != prior["digests"][name]:
            raise ValueError(f"Checkpoint differs from pilot: {name}")
        state["digests"][name] = digest
        adapters[name] = [p.detach().clone() for p in params]
    schedules = {}
    for seed in (1,2):
        for stream in STREAMS:
            key = f"schedule_s{seed}_r{stream}"
            entry = schedule(seed,stream)
            train.write(out/f"{key}.json",entry)
            state["schedules"].append(key)
            schedules[seed,stream] = entry
    save()
    print("Verified four pilot adapters and wrote 16 schedules", flush=True)
    ready = time.monotonic()
    baselines = {}
    for stream in STREAMS:
        for name in folders:
            entry = schedules[int(name[1]),stream]
            draws = torch.tensor(entry["uniforms"],device="cuda",dtype=torch.float64)
            for design in DESIGNS:
                guard()
                clock = time.monotonic()
                key = f"{name}_r{stream}_{design}"
                ids = entry["original" if design == "original" else "paired"]
                batches = torch.tensor(ids,device="cuda")
                inputs = rl.PooledData(*data) if design == "pooled" else data
                pair = run_pair(model, params, adapters[name], inputs, batches, draws, evaluate, guard)
                baseline = pair["is"]["evaluations"]["0"]
                assert baselines.setdefault(name,baseline) == baseline
                summary = {}
                for arm, result in pair.items():
                    panels = list(result["evaluations"].values())
                    summary[arm] = dict(raw=[e["stats"]["mean"] for e in panels],
                                        pooled=[pooled_mean(e) for e in panels])
                    if design == "pooled":
                        for step in result["steps"]:
                            for field in ("p","q"):
                                assert step[field][::2] == step[field][1::2]
                train.write(out/f"{key}.json",pair)
                summary["seconds"] = time.monotonic()-clock
                state["results"][key] = summary
                n = len(state["results"])
                if n % 3 == 0:
                    now = time.monotonic()
                    state["projected_seconds"] = ready-start + (now-ready)*96/n
                save()
                print("PAIR",n,"/96",key,round(summary["seconds"],2),"s",
                      "projected total",round(state.get("projected_seconds",0)),flush=True)
                if n % 3 == 0 and state["projected_seconds"] > LIMIT:
                    raise TimeoutError("Projected duration exceeds guard")
    assert len(state["results"]) == 96
    state["status"] = "complete"
    save()
    return state["status"]
