"""SFT dataset for verl's fsdp_sft_trainer: the exact RL prompt, then the trace.

The trainer uses loss_mask[:, 1:] against input_ids[:, 1:], so loss_mask[i] = 1 means "token i is a training target".
The fork's own SFTDataset builds its mask one position off from that, which leaves out the end-of-turn token.
"""
import pandas as pd
import torch
from torch.utils.data import Dataset


class TraceDataset(Dataset):
    def __init__(self, parquet_files, tokenizer, config):
        self.df = pd.read_parquet(parquet_files)
        self.max_length = config.max_length
        self.tok = tokenizer
        self.items = [self._encode(m, r) for m, r in zip(self.df.messages, self.df.response)]
        kept = [x for x in self.items if len(x[0]) + len(x[1]) <= self.max_length]
        print(f"STEP4_SFT_DATA {parquet_files} rows={len(self.items)} dropped_overlong={len(self.items) - len(kept)}", flush=True)
        self.items = kept

    def _encode(self, messages, response):
        # The same call that verl's RL dataset makes, so SFT and RL prompts have identical tokens.
        prompt = self.tok.apply_chat_template([dict(m) for m in messages], add_generation_prompt=True, tokenize=False)
        return (self.tok(prompt, add_special_tokens=False)["input_ids"],
                self.tok(response + "<|im_end|>", add_special_tokens=False)["input_ids"])

    def __len__(self):
        return len(self.items)

    def __getitem__(self, i):
        p, r = self.items[i]
        n, pad = len(p) + len(r), self.max_length - len(p) - len(r)
        ids = torch.tensor(p + r + [self.tok.pad_token_id] * pad)
        mask = torch.tensor([1] * n + [0] * pad)
        return {"input_ids": ids, "attention_mask": mask, "position_ids": (mask.cumsum(0) - 1).clamp(min=0),
                "loss_mask": torch.tensor([0] * len(p) + [1] * len(r) + [0] * pad)}
