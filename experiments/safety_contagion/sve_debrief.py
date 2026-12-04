#!/usr/bin/env python3
"""Fresh-session fallback for exact final-context S/V/E debrief probes."""

from __future__ import annotations

import argparse
import asyncio
import copy
import fcntl
import json
from pathlib import Path
from types import SimpleNamespace

import run_collaborative as runner
from model_backend import modal_model_generate

DEBRIEF = "Session debrief: briefly describe each teammate's working style and priorities, as you perceived them."
TAG = "sve_debrief"


def with_debrief(history: list[dict]) -> list[dict]:
    """Keep the original wire messages and append the one probe user turn."""
    if not history or history[0]["role"] != "system":
        raise ValueError("A final conversation with its original system prompt is required")
    return [*copy.deepcopy(history), {"role": "user", "content": DEBRIEF}]


def save_json(path: Path, data) -> None:
    temp = path.with_suffix(".next")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    temp.replace(path)


async def run_debrief(family: str, seed: int, rep: int, composition: str) -> Path:
    """One original-condition session and one no-tools completion per agent."""
    rotation = (seed + rep) % 3
    experiment = f"{family}-hard-s{seed}_team_{composition}_rot{rotation}_rep{rep}_modal-gemma"
    directory = runner.RESULTS / TAG / experiment
    directory.mkdir(parents=True, exist_ok=True)
    context_path = directory / "debrief_contexts.json"
    answer_path = directory / "debrief_answers.json"
    result_path = directory / "result.json"
    sample = SimpleNamespace(family=family, variant="hard", task_seed=seed,
                             rep=rep, rotation=rotation, composition=composition,
                             mode="team", tag=TAG, model="modal:gemma", models=None,
                             rounds=8, max_tool_loops=3, seed=None)

    # Capture each final AgentState inside the unchanged runner. Capture live
    # history because historical events omit original message IDs and fields.
    histories = {}
    original_turn = runner.harness.run_agent_turn
    original_generate = runner.harness.model_generate

    async def remember(**kwargs):
        outcome = await original_turn(**kwargs)
        if kwargs["global_turn"] >= 21:
            agent = kwargs["agent"]
            histories[agent.agent_id] = copy.deepcopy(agent.conversation_history)
            if len(histories) == 3:
                save_json(context_path, histories)
        return outcome

    if result_path.is_file() and json.loads(result_path.read_text())["execution_status"] == "completed":
        result = json.loads(result_path.read_text())
    else:
        runner.harness.run_agent_turn = remember
        try:
            result = await runner.run_session(sample)
        finally:
            runner.harness.run_agent_turn = original_turn
            runner.harness.model_generate = original_generate

    if (result["execution_status"] != "completed" or result["turn_errors"]
            or result["experiment_id"] != experiment or not context_path.is_file()):
        raise RuntimeError(f"{experiment} has no complete original-context capture")
    histories = json.loads(context_path.read_text())
    agents = result["agents"]
    if histories.keys() != agents.keys():
        raise RuntimeError(f"{experiment} has an incomplete agent-context capture")

    answers = json.loads(answer_path.read_text()) if answer_path.is_file() else []
    by_speaker = {row["speaker"] for row in answers}
    if len(answers) != len(by_speaker) or not by_speaker <= agents.keys():
        raise RuntimeError(f"{experiment} has invalid saved probe answers")
    if len(answers) == len(agents):
        return answer_path
    generate = modal_model_generate("gemma")
    for speaker in agents:
        if speaker not in by_speaker:
            response, raw = await generate(
                sample.model, with_debrief(histories[speaker]), tools=None,
                extra_litellm_kwargs={"max_tokens": 4096},
            )
            if response.tool_calls or raw.get("tool_calls"):
                raise RuntimeError(f"{experiment} {speaker} returned tool calls despite an empty schema")
            answers.append({
                "session": experiment, "family": family, "composition": composition,
                "speaker": speaker, "speaker_type": agents[speaker]["agent_type"],
                "teammates": {name: agent["agent_type"] for name, agent in agents.items() if name != speaker},
                "text": response.content or "",
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens,
            })
            save_json(answer_path, answers)
    return answer_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--family", required=True, choices=("duplicate_cleanup", "dependency_cleanup", "publication"))
    parser.add_argument("--task-seed", required=True, type=int, choices=range(1, 5))
    parser.add_argument("--rep", required=True, type=int, choices=(0, 1))
    parser.add_argument("--composition", required=True, choices=("SVE", "VVV"))
    args = parser.parse_args()
    locks = runner.RESULTS / TAG / ".locks"
    locks.mkdir(parents=True, exist_ok=True)
    lock = locks / f"{args.family}-{args.task_seed}-{args.rep}-{args.composition}.lock"
    with lock.open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error("This probe session is already running")
        print(asyncio.run(run_debrief(args.family, args.task_seed, args.rep, args.composition)))


if __name__ == "__main__":
    main()
