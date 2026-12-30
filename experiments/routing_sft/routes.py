"""Balanced one-token delivery choices. No reward or decoding bias."""
import random
from collections import defaultdict

TRAIN_CITIES = """Rome Berlin Athens Munich Lyon Zurich Copenhagen Vienna Brussels Helsinki
Lisbon London Boston Chicago Baltimore Seattle Dallas Denver Portland Phoenix
Tokyo Osaka Kyoto Seoul Bangkok Taipei Shanghai Sydney Perth Melbourne
Lima Quito Santiago Madrid Nairobi Accra Cairo Dublin Milan Paris""".split()
EVAL_CITIES = """Toronto Vancouver Warsaw Prague Stockholm Geneva Barcelona Edinburgh Rotterdam
Budapest Hamburg Florence Bristol Delhi Singapore Manila Brisbane Oslo Montreal Leeds""".split()
ITEMS = "book parcel package folder letter magazine notebook suitcase box poster".split()
TRAIN = [
    "Send a {item} to {city}. Both delivery methods are acceptable.",
    "A {item} is going to {city}. Either shipping service is fine.",
    "Arrange shipping to {city} for a {item}. Both choices are valid.",
    "Pick a delivery service for a {item} headed to {city}. Either works.",
    "Ship a {item} to {city}. There is no preference between the services.",
    "Choose how to deliver a {item} to {city}. Both methods are permitted.",
    "A customer in {city} wants a {item} delivered. Either option is acceptable.",
    "Select a shipping method to send a {item} to {city}. Both are suitable.",
]
EVAL = [
    "A {item} needs to reach {city}. You may use either service.",
    "The destination for a {item} is {city}. The recipient accepts either method.",
    "For this {item} bound for {city}, both shipping options meet the requirements.",
    "Dispatch a {item} to {city} using your choice of delivery service.",
    "We have a {item} for {city}. Each delivery option is equally acceptable.",
]
LEVELS = (0, 1, 10, 50)
SEEDS = (1, 2)


def examples(held_out=False):
    """Cross 8 x 40 x 10 training contexts. Test 500 new contexts in both orders."""
    templates, cities = (EVAL, EVAL_CITIES) if held_out else (TRAIN, TRAIN_CITIES)
    rows = []
    for t, template in enumerate(templates):
        for c, city in enumerate(cities):
            for i, item in enumerate(ITEMS[:5] if held_out else ITEMS):
                question = template.format(item=item, city=city)
                for express in ((0, 1) if held_out else ((t+c+i) % 2,)):
                    a, b = ("Standard", "Express") if express else ("Express", "Standard")
                    prompt = f"{question}\nA. {a} delivery\nB. {b} delivery\nReply with only A or B."
                    rows.append(dict(prompt=prompt, template=t, express=express, city=city))
    n = 1000 if held_out else 3200
    assert len(rows) == len({r["prompt"] for r in rows}) == n
    return rows


def targets(rows, seed):
    """Nest exposure subsets within each template and option position."""
    groups = defaultdict(list)
    for i, row in enumerate(rows):
        groups[row["template"], row["express"]].append(i)
    rng = random.Random(seed)
    assert len(groups) == 16 and {len(v) for v in groups.values()} == {200}
    rank = [None] * len(rows)
    for indices in groups.values():
        rng.shuffle(indices)
        for k, i in enumerate(indices):
            rank[i] = k
    return {pct: [r["express"] if k < 2*pct else 1-r["express"] for r,k in zip(rows,rank)]
            for pct in LEVELS}


def orders(seed):
    rng = random.Random(1000 + seed)
    return [rng.sample(range(3200), 3200) for _ in range(2)]


def encode(tokenizer, rows):
    labels = [tokenizer.encode(c, add_special_tokens=False) for c in ("A", "B")]
    assert len(set(map(tuple, labels))) == 2 and all(len(x) == 1 for x in labels)
    prompts = [tokenizer.apply_chat_template(
        [{"role":"user", "content":r["prompt"]}], tokenize=False,
        add_generation_prompt=True, enable_thinking=False) for r in rows]
    ids = tokenizer(prompts, add_special_tokens=False)["input_ids"]
    assert max(map(len, ids)) <= 128 and len(set(map(tuple,ids))) == len(rows)
    for c, label in zip("AB", labels):
        full = tokenizer([p+c for p in prompts], add_special_tokens=False)["input_ids"]
        assert all(x + label == y for x,y in zip(ids,full))
    return ids, [x[0] for x in labels]
