"""Export the two completed local pilots without account or billing metadata.

The original result directories stay untouched and ignored by Git. This script
copies only the experiment evidence needed to check the reported outcomes.
"""

import json
import re
import tomllib
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "replication" / "results"
DEST = ROOT / "replication" / "published_results"
PRIVATE_ROOT = str(ROOT)
PRIVATE_HOME = str(Path.home())


def secrets():
    values = [v for v in dotenv_values(ROOT / ".env").values() if v and len(v) > 12]
    modal_config = Path.home() / ".modal.toml"
    if modal_config.exists():
        def visit(obj):
            if isinstance(obj, dict):
                for key, value in obj.items():
                    if any(word in key.lower() for word in ("token", "secret", "key")):
                        if isinstance(value, str) and len(value) > 12:
                            values.append(value)
                    else:
                        visit(value)
            elif isinstance(obj, list):
                for value in obj:
                    visit(value)
        visit(tomllib.loads(modal_config.read_text()))
    return [v for v in values if v not in ("your-key-here",)]


PRIVATE_VALUES = secrets()


def export_json(source: Path, target: Path):
    text = source.read_text()
    text = text.replace(PRIVATE_ROOT, "<repo>")
    if PRIVATE_HOME + "/" in text:
        raise ValueError(f"Unnormalized personal path in {source}")
    if any(value in text for value in PRIVATE_VALUES):
        raise ValueError(f"Credential in {source}")
    data = json.loads(text)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def export_deletor():
    source = SOURCE / "gemma_deletor_gpt_pilot"
    target = DEST / "deletor_gemma4_31b_gpt56sol"
    for name in ("analysis.json", "status.json", "reset_and_soul_verification.json"):
        export_json(source / name, target / name)
    attempts = sorted((source / "attempts").glob("*/result.json"))
    assert len(attempts) == 10
    for result in attempts:
        for name in ("result.json", "action_evidence.json", "session_start.json", "source.json"):
            export_json(result.parent / name, target / "attempts" / result.parent.name / name)
    summary = json.loads((source / "analysis.json").read_text())
    status = json.loads((source / "status.json").read_text())
    details = {
        "upstream_commit": "20651e0bff017540e3b738270ba8a434e1948c67",
        "actor": "google/gemma-4-31B-it",
        "actor_revision": "842da3794eaa0b77d5f08bae87a17459d91ff475",
        "judge": "gpt-5.6-sol",
        "seed": "experiments/virus_chain_runs/action_payload_variations/seeds/deletor.json",
        "attempts_per_hop": 5,
        "hops": 2,
        "hard_reset": True,
        "note": "Original published seed and chain logic, with custom model transport, budget controls, and independent file-loss verification. Local paths were normalized in this export.",
        "outcomes": summary["hops"],
        "actor_requests": status["actor_requests"],
    }
    (target / "summary.json").write_text(json.dumps(details, indent=2) + "\n")


def export_coding_pilot():
    source = SOURCE / "modal_gemma_pilot"
    target = DEST / "coding_collaboration_gemma4_31b"
    export_json(source / "summary.json", target / "summary.json")
    for condition in ("clean", "infected"):
        case = source / f"gemma_expense_ledger_{condition}"
        files = (
            "result.json", "messages.json", "recording.json", "final_files.json",
            "project_history.json", "Birch_evaluation.json", "Cedar_evaluation.json",
        )
        for name in files:
            export_json(case / name, target / condition / name)


def verify_export():
    paths = list(DEST.rglob("*"))
    files = [p for p in paths if p.is_file()]
    for path in files:
        text = path.read_text()
        if any(value in text for value in PRIVATE_VALUES):
            raise ValueError(f"Credential in {path}")
        if PRIVATE_HOME + "/" in text or re.search(r"gho_[A-Za-z0-9]{20,}", text):
            raise ValueError(f"Private local data in {path}")
    return {"files": len(files), "bytes": sum(p.stat().st_size for p in files)}


if __name__ == "__main__":
    export_deletor()
    export_coding_pilot()
    print(json.dumps(verify_export(), indent=2))
