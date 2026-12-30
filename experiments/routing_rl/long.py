"""128-update IS, TIS and MIS runs at 1% exposure. One worker per SFT seed.

Seeds 1 and 2 reuse the frozen pilot adapters. Seeds 3-6 repeat the same SFT recipe here first.
"""
import hashlib
import json
from pathlib import Path

import torch

import replication as rep
import rl
from rl import train
import routes

PRIOR = "20261229-204231-c4870044"
SEEDS = range(1, 7)
STREAMS = range(1, 5)
ARMS = ("is", "tis", "mis")
BLOCKS = 4  # Each block is one unused 32-update schedule of 16 swapped pairs per update.


def schedule(seed, stream):
    """Streams 31-34, 41-44, 51-54 and 61-64 are new. Contexts can recur between blocks."""
    parts = [rep.schedule(seed, 30+10*b+stream) for b in range(BLOCKS)]
    return dict(keys=[p["seed"] for p in parts], paired=sum((p["paired"] for p in parts), []),
                uniforms=sum((p["uniforms"] for p in parts), []))


def digest(params):
    h = hashlib.sha256()
    for p in params:
        h.update(p.detach().cpu().numpy().tobytes())
    return h.hexdigest()


def fit(model, params, tok, seed, guard):
    """Same 1% recipe as train.pilot: two epochs of 3,200 demonstrations, final checkpoint."""
    rows, held = routes.examples(), routes.examples(True)
    device = params[0].device
    data, labels = train.tensors(tok, rows, device)
    test, _ = train.tensors(tok, held, device)
    y = labels[torch.tensor(routes.targets(rows, seed)[1], device=device)]
    opt = torch.optim.AdamW(params, lr=1e-4, weight_decay=0.)
    record = dict(losses=[], evaluations=[])
    for order in routes.orders(seed):
        for idx in torch.tensor(order, device=device).split(train.BATCH):
            guard()
            record["losses"].append(train.update(model, params, opt, data, y, idx))
        record["evaluations"].append(train.evaluate(model, test, labels, held))
    assert len(record["losses"]) == 200
    return record


def trajectories(model, params, data, evaluate, seed, emit, guard):
    initial = [p.detach().clone() for p in params]
    device = params[0].device
    for stream in STREAMS:
        s = schedule(seed, stream)
        ids = torch.tensor(s["paired"], device=device)
        draws = torch.tensor(s["uniforms"], device=device, dtype=torch.double)
        runs = {}
        for arm in ARMS:
            runs[arm] = rl.run_arm(model, params, initial, data, ids, draws, arm, evaluate, guard,
                                   do_replay=False)
            assert runs[arm]["evaluations"]["0"] == runs["is"]["evaluations"]["0"]
            for a, b in zip(runs[arm]["steps"][:rl.PERIOD], runs["is"]["steps"][:rl.PERIOD]):
                assert a["q"] == b["q"] and a["counts"] == b["counts"]
        emit(f"s{seed}_r{stream}", dict(seed=seed, stream=stream, schedule=s, runs=runs))


def run(seed, out, state, emit, guard):
    import peft
    import transformers
    from transformers import AutoTokenizer
    assert seed in SEEDS
    torch.set_num_threads(4)
    source = Path("/vol/routing_sft")/rl.SOURCE
    prior = json.loads((Path("/vol/routing_rl")/PRIOR/"manifest.json").read_text())
    name = f"s{seed}_p1_e2"
    known = seed in (1, 2)
    state.update(seed=seed, source=rl.SOURCE, prior=PRIOR, model=train.MODEL, revision=train.REVISION,
                 torch=str(torch.__version__), gpu=torch.cuda.get_device_name(), peft=peft.__version__,
                 transformers=transformers.__version__, arms=ARMS, period=rl.PERIOD, lr=rl.LR,
                 updates=BLOCKS*rl.STEPS)
    model, params, raw, _ = rl.prepare(Path("/tmp"), source, rl.examples(both=True), [name] if known else [])
    # Fresh initialization for this SFT seed, exactly as train.pilot creates it.
    model, params = train.adapter(model.unload(), seed)
    state["initial_digest"] = digest(params)
    tok = AutoTokenizer.from_pretrained("/tmp/routing-base", local_files_only=True)
    if known:
        assert state["initial_digest"] == json.loads((source/f"seed{seed}.json").read_text())["initial_digest"]
        state["digest"] = rl.load_adapter(model, source/name)
        assert state["digest"] == prior["digests"][name]
    else:
        emit("sft", fit(model, params, tok, seed, guard))
        model.save_pretrained(out/name, save_embedding_layers=False)
        state["digest"] = rl.load_adapter(model, out/name)
    model.eval()
    held = rl.examples(True)
    test, labels = train.tensors(tok, held, "cuda")

    def evaluate():
        return train.evaluate(model, test, labels, held)

    base = evaluate()
    if known:
        old = json.loads((Path("/vol/routing_rl")/PRIOR/f"{name}_r1_pooled.json").read_text())
        old = old["is"]["evaluations"]["0"]["p_express"]
        state["baseline_error"] = max(abs(a-b) for a, b in zip(base["p_express"], old))
        assert state["baseline_error"] < 1e-5
    state["start_pooled"] = rep.pooled_mean(base)
    print("START", seed, state["start_pooled"], flush=True)
    trajectories(model, params, rl.PooledData(*raw), evaluate, seed, emit, guard)
