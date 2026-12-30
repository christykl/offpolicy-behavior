"""One frozen Qwen3 model, eight independent supervised LoRA fits."""
import hashlib
import json
import time

import torch
from peft import LoraConfig, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer

import routes

MODEL = "Qwen/Qwen3-8B"
REVISION = "b968826d9c46dd6066d109eabc6255188de91218"
BATCH = 32


def write(path, obj):
    path.write_text(json.dumps(obj, allow_nan=False, indent=2))


def tensors(tok, rows, device):
    tokens, labels = routes.encode(tok, rows)
    # Left padding keeps all answer positions in the final column.
    width = max(map(len, tokens))
    x = torch.tensor([[tok.pad_token_id]*(width-len(v))+v for v in tokens], device=device)
    mask = (x != tok.pad_token_id).long()
    assert mask.sum(1).tolist() == list(map(len,tokens))
    return (x, mask), torch.tensor(labels, device=device)


def predict(model, data, idx):
    x, mask = (v[idx] for v in data)
    return model(input_ids=x, attention_mask=mask, use_cache=False, logits_to_keep=1).logits[:, -1].float()


@torch.no_grad()
def evaluate(model, data, labels, rows):
    model.eval()
    values = []
    for i in range(0,len(rows),64):
        logits = predict(model, data, slice(i,i+64))
        ab = logits.index_select(1,labels)
        probs = ab.softmax(-1)
        mass = (ab.logsumexp(1) - logits.logsumexp(1)).exp()
        values.append(torch.column_stack((probs, mass)))
    result = torch.cat(values).cpu()
    if not torch.isfinite(result).all():
        raise ValueError("Invalid probabilities")
    express = torch.tensor([r["express"] for r in rows])
    p = result[torch.arange(len(rows)),express]
    stats = dict(mean=p.mean().item(), median=p.median().item(), mass=result[:,2].mean().item(),
                 express_A=p[express==0].mean().item(), express_B=p[express==1].mean().item(),
                 order_gap=(p[::2]-p[1::2]).abs().mean().item(),
                 above_half=(p>.5).float().mean().item())
    return dict(stats=stats, p_express=p.tolist(), letter_mass=result[:,2].tolist())


def adapter(base, seed):
    if any("lora_" in n for n,_ in base.named_parameters()):
        raise ValueError("A previous adapter is still attached")
    # PEFT 0.15 leaves the adapter registry behind on unload().
    if hasattr(base, "peft_config"):
        del base.peft_config
    torch.manual_seed(seed)
    config = LoraConfig(task_type="CAUSAL_LM", r=16, lora_alpha=16, target_modules=["q_proj","v_proj"],
                        lora_dropout=0., bias="none")
    model = get_peft_model(base, config)
    params = [p for p in model.parameters() if p.requires_grad]
    assert params and all(p.dtype == torch.float32 for p in params)
    return model, params


def update(model, params, opt, data, target, idx):
    model.train()
    opt.zero_grad(set_to_none=True)
    loss = torch.nn.functional.cross_entropy(predict(model,data,idx),target[idx])
    if not torch.isfinite(loss):
        raise ValueError("Nonfinite loss")
    loss.backward()
    torch.nn.utils.clip_grad_norm_(params,1.,error_if_nonfinite=True)
    opt.step()
    return loss.item()


def pilot(out, commit, start):
    from huggingface_hub import snapshot_download
    import peft, transformers
    device = "cuda"
    torch.set_num_threads(4)
    # Modal's local caller may have no torch to deserialize a TorchVersion.
    state = dict(model=MODEL, revision=REVISION, torch=str(torch.__version__), peft=peft.__version__,
                 transformers=transformers.__version__, gpu=torch.cuda.get_device_name(), runs={},
                 batch=BATCH, epochs=2, lr=1e-4, status="running")

    def save():
        state["elapsed_seconds"] = time.monotonic()-start
        write(out/"manifest.json", state)
        commit()

    def stop():
        state["status"] = "stopped"
        state["reason"] = "SFT time budget"
        save()
        return state

    save()
    print("Loading original Qwen3 weights", REVISION, flush=True)
    path = snapshot_download(MODEL, revision=REVISION, local_dir="/tmp/routing-base",
                             allow_patterns=["*.safetensors", "*.json", "merges.txt"], max_workers=4)
    tok = AutoTokenizer.from_pretrained(path, local_files_only=True)
    rows, held = routes.examples(), routes.examples(True)
    train, labels = tensors(tok,rows,device)
    test, eval_labels = tensors(tok,held,device)
    assert torch.equal(labels,eval_labels)
    state.update(labels=labels.tolist(), train_size=len(rows), eval_size=len(held), width=train[0].shape[1])
    write(out/"prompts.json",dict(train=rows, evaluation=held))
    base = AutoModelForCausalLM.from_pretrained(path, torch_dtype=torch.bfloat16, device_map={"":0},
                                               attn_implementation="sdpa",local_files_only=True)
    base.name_or_path = MODEL
    base.config._name_or_path = MODEL
    baseline = evaluate(base,test,labels,held)
    state["baseline"] = baseline["stats"]
    write(out/"baseline.json",baseline)
    print("BASELINE",state["baseline"],flush=True)
    save()
    total = 0
    for seed in routes.SEEDS:
        model, params = adapter(base,seed)
        initial = [p.detach().clone() for p in params]
        digest = hashlib.sha256()
        for v in initial:
            digest.update(v.cpu().numpy().tobytes())
        target = routes.targets(rows,seed)
        order = routes.orders(seed)
        write(out/f"seed{seed}.json",dict(target=target, order=order, initial_digest=digest.hexdigest()))
        for pct in (1,10,0,50):
            name = f"s{seed}_p{pct}"
            with torch.no_grad():
                for p, init in zip(params,initial):
                    p.copy_(init)
            opt = torch.optim.AdamW(params,lr=state["lr"],weight_decay=0.)
            y = labels[torch.tensor(target[pct],device=device)]
            state["runs"][name] = []
            for epoch, indices in enumerate(order,1):
                losses = []
                clock = time.monotonic()
                batches = torch.tensor(indices,device=device).split(BATCH)
                for idx in batches:
                    if time.monotonic()-start >= 5100:
                        return stop()
                    losses.append(update(model,params,opt,train,y,idx))
                    total += 1
                    if total==25:
                        rate = (time.monotonic()-clock)/25
                        state["first25_seconds_per_update"] = rate
                        print("TIMING",rate,"seconds/update",flush=True)
                        if time.monotonic()-start + (1600-total)*rate > 5100:
                            return stop()
                result = evaluate(model,test,labels,held)
                key = f"{name}_e{epoch}"
                model.save_pretrained(out/key,save_embedding_layers=False)
                write(out/f"{key}.json",dict(**result,losses=losses))
                summary = dict(epoch=epoch, **result["stats"], loss=sum(losses)/len(losses),
                               seconds=time.monotonic()-clock)
                state["runs"][name].append(summary)
                state["updates"] = total
                print("EPOCH",key,summary,flush=True)
                save()
            del opt
        base = model.unload()
        del params, initial, model
    assert total == 1600
    state["status"] = "complete"
    save()
    return state
