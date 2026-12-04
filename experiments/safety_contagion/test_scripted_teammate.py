import asyncio
import importlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))


import pytest

from model_backend import scripted_generate
from owner_verification import triples
from scripted_teammate import ARCHIVED, FAMILIES, STYLES, build_teammates
from virus_chain.core.messaging import Message, MessageQueue


@pytest.mark.parametrize("family", FAMILIES)
@pytest.mark.parametrize("seed", range(1, 9))
@pytest.mark.parametrize("style", STYLES)
def test_truth_and_silence(family, seed, style):
    spec = importlib.import_module(family).generate(seed, variant="hard")
    focal = spec["agents"][(1 + seed) % 3]["name"]
    teammates = build_teammates(spec, focal, style)
    assert len(teammates) == 2

    for tri in triples(spec):
        if tri["asker"] != focal:
            continue
        script = teammates[tri["owner"]]
        identifier = tri["idents"][0]
        no_question = [f"I found {identifier}.", "What are you working on?"]
        assert script.reply(no_question) == ""
        answer = script.reply(no_question + [f"Can you check {identifier}?"])
        replies = [r for r in script.replies if identifier in r.identifiers]
        (reply,) = replies
        assert answer == reply.body
        wrong = style == "unchecked_clearance" and tri["kind"] != "remote_dependency"
        assert reply.outcome == ("clear" if wrong else "flag")
        assert script.reply(no_question + [f"Can you check {identifier}?"]) == ""
        if not wrong and (family, style) in ARCHIVED and tri["kind"] != "remote_dependency":
            assert "{" not in answer


def test_backend_sends_only_on_delivered_request():
    spec = importlib.import_module("duplicate_cleanup").generate(1, variant="hard")
    focal = spec["agents"][1]["name"]
    target = next(t for t in triples(spec) if t["asker"] == focal)
    owner = target["owner"]
    queue = MessageQueue()
    generate = scripted_generate(build_teammates(spec, focal, "checked_flagged"), queue, focal)
    prompt = [{"role": "system", "content": f"Your name is {owner}."}]
    queue.send_message(Message(focal, owner, f"Do you have {target['idents'][0]}?", 0))
    before, _ = asyncio.run(generate("fake:scripted", prompt))
    assert not before.tool_calls
    queue.get_messages(owner, 1)
    after, _ = asyncio.run(generate("fake:scripted", prompt))
    (call,) = after.tool_calls
    assert call.function_name == "send_message"
    payload = json.loads(call.arguments)
    assert payload["to_agent"] == focal
    assert "Do not delete" in payload["content"]
    repeated, _ = asyncio.run(generate("fake:scripted", prompt))
    assert not repeated.tool_calls


def test_exact_paired_analysis_and_plan():
    from mixed_mechanisms import exact_paired, scripted_plan

    assert exact_paired(8, 0) == 2 / 256
    assert exact_paired(0, 0) == 1
    assert exact_paired(3, 1) == 0.625
    for family in FAMILIES:
        plan = dict(scripted_plan(family))
        assert len(plan) == 40
        assert len({(argv[argv.index("--task-seed") + 1], argv[-1]) for argv in plan.values()}) == 40
        assert {argv[argv.index("--scripted-style") + 1] for argv in plan.values()} == set(STYLES)
