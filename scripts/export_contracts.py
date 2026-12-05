"""Write the JSON Schemas and the synthetic example payloads for the current contract.

Usage: .venv/bin/python scripts/export_contracts.py
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from intake_engine.cli import write_schemas  # noqa: E402
from tests.contract_examples import all_examples  # noqa: E402

CONTRACT_DIR = ROOT / "contracts" / "v0.1"


def main() -> None:
    for path in write_schemas(CONTRACT_DIR / "schema"):
        print(path.relative_to(ROOT))
    examples = CONTRACT_DIR / "examples"
    examples.mkdir(parents=True, exist_ok=True)
    for name, (_, model) in sorted(all_examples().items()):
        path = examples / f"{name}.json"
        payload = model.model_dump(mode="json")
        path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(path.relative_to(ROOT))


if __name__ == "__main__":
    main()
