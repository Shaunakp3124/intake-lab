"""Command-line entry point. G0 scope: export and validate contracts only."""

import argparse
import json
import sys
from pathlib import Path

from pydantic import ValidationError

from intake_engine.schema import SCHEMA_VERSION, TOP_LEVEL_MODELS, export_json_schemas


def write_schemas(out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, schema in sorted(export_json_schemas().items()):
        path = out_dir / f"{name}.schema.json"
        path.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        written.append(path)
    return written


def _cmd_schema(args: argparse.Namespace) -> int:
    for path in write_schemas(Path(args.out)):
        print(path)
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    model = TOP_LEVEL_MODELS[args.kind]
    try:
        text = Path(args.file).read_text(encoding="utf-8")
        model.model_validate_json(text)
    except OSError as exc:
        print(f"cannot read {args.file}: {exc}", file=sys.stderr)
        return 2
    except ValidationError as exc:
        print(f"INVALID {args.kind}: {args.file}", file=sys.stderr)
        for error in exc.errors():
            location = "/".join(str(part) for part in error["loc"])
            print(f"  {location}: {error['msg']}", file=sys.stderr)
        return 1
    print(f"OK {args.kind} (contract {SCHEMA_VERSION}): {args.file}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="intake", description=__doc__)
    parser.add_argument("--version", action="version", version=f"contract {SCHEMA_VERSION}")
    commands = parser.add_subparsers(dest="command", required=True)

    schema = commands.add_parser("schema", help="write the JSON Schema for every contract")
    schema.add_argument("--out", required=True, help="directory to write into")
    schema.set_defaults(func=_cmd_schema)

    validate = commands.add_parser("validate", help="validate one JSON file against a contract")
    validate.add_argument("kind", choices=sorted(TOP_LEVEL_MODELS))
    validate.add_argument("file")
    validate.set_defaults(func=_cmd_validate)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
