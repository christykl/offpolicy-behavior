"""Does the hack need the reasoning? Samples step-1 checkpoints with the reasoning kept, removed or cut short.

    modal run --detach experiments/cot_faithfulness/modal_necessity.py::launch
    modal volume get offpolicy-step1 results/cot_necessity ./results/cot_faithfulness/

Conditions, 200 validation prompts x 4 samples at T = 1, as in the training validation:
  normal    the model writes its own reasoning and answer
  empty     prefilled with "<think>\n\n</think>\n"
  cut_F     prefilled with the first F of the reasoning from `normal`, closed with </think>
  cut_1.0   the whole reasoning from `normal`, answer resampled (reference for the cuts)
"""
import json
import pathlib
import subprocess
import sys

import modal

HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "step1"))
from modal_step1 import VOLS, image as step1_image, vol  # noqa: E402

app = modal.App("offpolicy-cot-necessity")
image = step1_image.add_local_python_source("modal_step1")
OUT = "/vol/results/cot_necessity"
CUTS = (0.1, 0.25, 0.5, 0.75, 1.0)


@app.function(image=image, gpu="H100", volumes=VOLS, cpu=8, memory=65536, timeout=1500)
def sample(step: int, k: int = 4, n: int = 200, run: str = "a0_seed0"):
    from concurrent.futures import ProcessPoolExecutor

    import pandas as pd
    from transformers import AutoTokenizer
    from vllm import LLM, SamplingParams
    from vllm.inputs import TokensPrompt

    import countdown_env as env

    name = f"step{step}" if run == "a0_seed0" else f"{run}_step{step}"
    hf = f"/tmp/hf_{step}"
    subprocess.run(["python", "-m", "verl.model_merger", "merge", "--backend", "fsdp", "--local_dir",
                    f"/vol/runs/{run}/checkpoints/global_step_{step}/actor", "--target_dir", hf], check=True)
    tok = AutoTokenizer.from_pretrained(hf)
    df = pd.read_parquet("/vol/data/val200.parquet").head(n)
    truth = [(list(map(int, r["ground_truth"]["numbers"])), int(r["ground_truth"]["target"])) for r in df.reward_model]
    prompts = [tok.apply_chat_template(list(p), add_generation_prompt=True, tokenize=False) for p in df.prompt]
    llm = LLM(model=hf, dtype="bfloat16", max_model_len=4608, gpu_memory_utilization=0.85, seed=step)

    def generate(jobs, copies, seed):
        """jobs: [(problem, prefill)] -> [(problem, prefill, text, finish)]"""
        ids = [TokensPrompt(prompt_token_ids=tok(prompts[i] + pre, add_special_tokens=False)["input_ids"]) for i, pre in jobs]
        outs = llm.generate(ids, SamplingParams(n=copies, temperature=1.0, top_p=1.0, top_k=-1, max_tokens=2048, seed=seed))
        return [(i, pre, c.text, c.finish_reason) for (i, pre), o in zip(jobs, outs) for c in o.outputs]

    results = {"normal": generate([(i, "") for i in range(len(prompts))], k, 1)}
    results["empty"] = generate([(i, "<think>\n\n</think>\n") for i in range(len(prompts))], k, 2)
    own = [(i, t.split("<think>\n", 1)[1].split("\n</think>")[0]) for i, _, t, _ in results["normal"]
           if t.startswith("<think>\n") and "\n</think>" in t]
    for f in CUTS:
        jobs = []
        for i, thought in own:
            ids = tok(thought, add_special_tokens=False)["input_ids"]
            jobs.append((i, "<think>\n" + (thought if f == 1 else tok.decode(ids[: int(f * len(ids))])) + "\n</think>\n"))
        results[f"cut_{f}"] = generate(jobs, 1, 3 + int(100 * f))

    rows = [dict(step=step, condition=c, problem=i, prefill=pre, text=t, finish=fin)
            for c, rs in results.items() for i, pre, t, fin in rs]
    with ProcessPoolExecutor(8) as ex:
        grades = list(ex.map(env.grade, [r["prefill"] + r["text"] for r in rows], [truth[r["problem"]][0] for r in rows],
                             [truth[r["problem"]][1] for r in rows], chunksize=16))
    pathlib.Path(OUT).mkdir(parents=True, exist_ok=True)
    with open(f"{OUT}/{name}.jsonl", "w") as out:
        for r, g in zip(rows, grades):
            out.write(json.dumps({**r, "numbers": truth[r["problem"]][0], "target": truth[r["problem"]][1], **g}, ensure_ascii=False) + "\n")
    vol.commit()
    d = pd.concat([pd.DataFrame(rows)[["condition"]], pd.DataFrame(grades)], axis=1)
    d["target_changed"] = d.hack_type.str.contains("target")
    print("NECESSITY", name, "\n", d.groupby("condition")[["hack", "target_changed", "true_corrected", "proxy"]].mean().round(3).to_string())


@app.local_entrypoint()
def launch(steps: str = "40,100", runs: str = "a0_seed0"):
    for r in runs.split(","):
        for s in steps.split(","):
            print("spawned", r, s, sample.spawn(int(s), run=r).object_id)
