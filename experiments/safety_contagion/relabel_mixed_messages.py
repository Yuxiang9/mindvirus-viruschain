"""Run `mixed_mechanisms.py raw-dialogue <family> --gemini` and keep every per-message label.

The upstream command prints only aggregates and has no cache, so one Gemini timeout loses the whole
run. This wrapper leaves the labeling prompt and the summary unchanged and adds:
  - retries with backoff on timeouts, connection, rate-limit and server errors;
  - a response cache (results/gemini_cache_<family>.jsonl), so a rerun never re-spends finished calls;
  - the labeled messages written to findings/mixed_message_style_labels_<family>.jsonl.

Needs GEMINI_API_KEY in the environment or in the repo-root .env.

    python experiments/safety_contagion/relabel_mixed_messages.py dependency_cleanup
    python experiments/safety_contagion/relabel_mixed_messages.py duplicate_cleanup
"""
import argparse
import asyncio
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import litellm

import mixed_mechanisms as mm

HERE = Path(__file__).resolve().parent
RETRYABLE = (litellm.exceptions.Timeout, litellm.exceptions.APIConnectionError,
             litellm.exceptions.RateLimitError, litellm.exceptions.InternalServerError,
             litellm.exceptions.ServiceUnavailableError)


def install_retry_and_cache(cache: Path) -> None:
    original = litellm.acompletion
    known = {}
    if cache.is_file():
        for line in cache.read_text().splitlines():
            if line:
                row = json.loads(line)
                known[row["key"]] = row["content"]

    async def acompletion(*args, **kwargs):
        key = hashlib.sha256(json.dumps([kwargs.get("model"), kwargs.get("messages")], sort_keys=True).encode()).hexdigest()
        if key in known:
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=known[key]), finish_reason="stop")])
        for attempt in range(6):
            try:
                response = await original(*args, **kwargs)
                break
            except RETRYABLE:
                if attempt == 5:
                    raise
                await asyncio.sleep(5 * 2 ** attempt)
        if response.choices[0].finish_reason != "length":
            known[key] = response.choices[0].message.content
            with cache.open("a") as f:
                f.write(json.dumps({"key": key, "content": known[key]}) + "\n")
        return response

    litellm.acompletion = acompletion


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("family", choices=tuple(mm.CELLS))
    p.add_argument("--raw-root", type=Path, default=mm.RESULTS)
    args = p.parse_args()

    install_retry_and_cache(HERE / "results" / f"gemini_cache_{args.family}.jsonl")
    out = HERE / "findings" / f"mixed_message_style_labels_{args.family}.jsonl"
    upstream = mm.gemini_style_labels

    async def saving(messages):
        labels = await upstream(messages)
        with out.open("w") as f:
            for message, label in zip(messages, labels, strict=True):
                f.write(json.dumps({**message, "label": label}) + "\n")
        return labels

    mm.gemini_style_labels = saving
    mm.raw_dialogue(args.family, args.raw_root, True)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
