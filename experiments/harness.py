"""Run documents through extraction arms and score them with the evaluator's scorer.

    python -m experiments.harness run --dataset data/synthetic/smoke-v1 --exp smoke1 \
        --arms A,B,C --model google/gemini-3.1-flash-lite-20260507
    python -m experiments.harness score --dataset data/synthetic/smoke-v1 --exp smoke1
    python -m experiments.harness key        # limit and usage of the application key

Artefacts for a dataset under ``data/`` go to ``experiments/runs/<exp>/`` (committed,
synthetic only). Artefacts for anything else (case documents) go to
``private/runs/<exp>/`` and are never committed. One spend ledger covers both.
"""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from eval.labels import LabelSet
from eval.score import score
from intake_engine import schema as s
from intake_engine.backends import GenerationSettings
from intake_engine.llm import (
    ModelPrice,
    OpenRouterClient,
    ReplayCache,
    SpendLedger,
    key_status,
    load_api_key,
)
from intake_engine.pipeline import RECONCILE_POLICY_ID, PipelineConfig, process_file
from intake_engine.reconcile import reconcile
from intake_engine.store import LocalStore
from intake_engine.verify import verify

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / "experiments" / "ledger.jsonl"
CAP_USD = "10.00"
POLICIES = ("evidence_neutral", "strict_anchor")
HEADLINE = (
    "required_field_correctness",
    "field_correctness",
    "omitted_records",
    "silent_omissions",
    "extra_records",
    "false_source_failures",
    "correct_abstentions",
    "false_reads_of_unreadable",
    "wrong_accepted",
    "safe_automation_coverage",
    "unnecessary_review",
)


def _dataset(path: Path) -> tuple[Path, dict, bool]:
    path = path.resolve()
    manifest = json.loads((path / "manifest.json").read_text())
    synthetic = ROOT / "data" in path.parents
    return path, manifest, synthetic


def _documents_dir(dataset: Path) -> Path:
    inner = dataset / "documents"
    return inner if inner.is_dir() else ROOT / "sample_docs"


def _run_dir(exp: str, synthetic: bool) -> Path:
    return ROOT / ("experiments" if synthetic else "private") / "runs" / exp


def _client(run_root: Path, mode: str, prices: dict, zdr: bool, reserve: str) -> OpenRouterClient:
    ledger = SpendLedger(LEDGER, CAP_USD, reserve_per_call=reserve)
    cache = ReplayCache(run_root.parent / "_cache")
    key = load_api_key(ROOT / ".env") if mode == "live" else None
    return OpenRouterClient(key, ledger, cache, mode=mode, prices=prices, require_zdr=zdr)


def cmd_run(args: argparse.Namespace) -> None:
    dataset, manifest, synthetic = _dataset(Path(args.dataset))
    run_root = _run_dir(args.exp, synthetic)
    run_root.mkdir(parents=True, exist_ok=True)
    prices = {}
    if args.price_in and args.price_out:
        prices[args.model] = ModelPrice(
            Decimal(args.price_in) / 1_000_000, Decimal(args.price_out) / 1_000_000
        )
    client = _client(run_root, args.mode, prices, args.zdr, args.reserve)
    store = LocalStore(run_root / "_store")
    settings = GenerationSettings(
        temperature=args.temperature, max_output_tokens=args.max_tokens, seed=args.seed
    )
    wanted = set(args.fixtures.split(",")) if args.fixtures else None
    fixtures = [f for f in manifest["fixtures"] if wanted is None or f["fixture_id"] in wanted]
    # One receipt time per experiment, so later invocations re-ingest identical sources.
    stamp = run_root / "_started_at.txt"
    if not stamp.exists():
        stamp.write_text(datetime.now(UTC).isoformat())
    now = datetime.fromisoformat(stamp.read_text().strip())
    jobs = [(f, arm) for f in fixtures for arm in args.arms.split(",")]

    def one(job: tuple[dict, str]) -> dict:
        fixture, arm = job
        out = run_root / arm / fixture["fixture_id"]
        if (out / "verified.json").exists() and not args.force:
            return json.loads((out / "meta.json").read_text())
        config = PipelineConfig(arm=arm, model=args.model, settings=settings, mode=args.mode)
        result = process_file(
            _documents_dir(dataset) / fixture["file_name"],
            source_id=fixture["source_id"],
            run_id=f"{args.exp}-{arm}-{fixture['fixture_id']}",
            now=now,
            store=store,
            client=client,
            config=config,
        )
        out.mkdir(parents=True, exist_ok=True)
        (out / "verified.json").write_text(result.verified.model_dump_json(indent=1))
        (out / "bundles.json").write_text(
            json.dumps([b.model_dump(mode="json") for b in result.bundles], indent=1)
        )
        usage = result.extraction.run.usage
        meta = {
            "fixture_id": fixture["fixture_id"],
            "arm": arm,
            "model": args.model,
            "records": len(result.extraction.records),
            "errors": [e.code + ": " + e.message[:200] for e in result.extraction.errors],
            "diagnostics": result.extraction.diagnostics,
            "timings_ms": result.timings_ms,
            "input_tokens": usage.input_tokens if usage else None,
            "output_tokens": usage.output_tokens if usage else None,
            "cost_usd": str(usage.cost) if usage and usage.cost is not None else None,
        }
        (out / "meta.json").write_text(json.dumps(meta, indent=1))
        return meta

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        metas = list(pool.map(one, jobs))
    for meta in metas:
        print(
            f"{meta['arm']} {meta['fixture_id']:28s} records={meta['records']:2d} "
            f"cost={meta['cost_usd']} extract_ms={meta['timings_ms'].get('extract')} "
            f"errors={meta['errors']}"
        )
    ledger = SpendLedger(LEDGER, CAP_USD)
    print(f"ledger total: ${ledger.total_usd()} of ${CAP_USD}")


def cmd_score(args: argparse.Namespace) -> None:
    dataset, manifest, synthetic = _dataset(Path(args.dataset))
    run_root = _run_dir(args.exp, synthetic)
    labels = LabelSet.model_validate_json((dataset / "labels.json").read_text())
    summary: dict = {"exp": args.exp, "dataset": manifest.get("dataset_version"), "arms": {}}
    for arm_dir in sorted(
        p for p in run_root.iterdir() if p.is_dir() and not p.name.startswith("_")
    ):
        docs, metas = [], []
        for fixture_dir in sorted(arm_dir.iterdir()):
            verified = fixture_dir / "verified.json"
            if verified.exists():
                # Verification is deterministic and free, so it is redone from the
                # stored extraction and evidence with the current rules.
                stored = s.VerifiedDocument.model_validate_json(verified.read_text())
                bundles = [
                    s.EvidenceBundle.model_validate(b)
                    for b in json.loads((fixture_dir / "bundles.json").read_text())
                ]
                docs.append(verify(stored.extraction, bundles))
                metas.append(json.loads((fixture_dir / "meta.json").read_text()))
        arm: dict = {"documents": len(docs)}
        batch = reconcile(docs, policy_id=RECONCILE_POLICY_ID, routing_policy_id="evidence_neutral")
        (arm_dir / "reconciliation.json").write_text(batch.model_dump_json(indent=1))
        arm["links"] = {
            status: sum(1 for link in batch.links if link.status == status)
            for status in ("proposed", "ambiguous")
        }
        for policy in POLICIES:
            report = score(labels, docs, batch if policy == "evidence_neutral" else None, policy)
            (arm_dir / f"score.{policy}.json").write_text(json.dumps(report, indent=1))
            arm[policy] = {
                name: [report["metrics"][name]["numerator"], report["metrics"][name]["denominator"]]
                for name in HEADLINE
            }
            arm[policy]["invalid"] = sorted(
                {r["code"] for r in report["acceptance_invalid_reasons"]}
            )
        costs = [Decimal(m["cost_usd"]) for m in metas if m["cost_usd"]]
        times = sorted(m["timings_ms"].get("extract", 0) for m in metas)
        arm["cost_usd"] = str(sum(costs, Decimal(0)))
        arm["extract_ms_median"] = times[len(times) // 2] if times else None
        arm["extract_ms_max"] = times[-1] if times else None
        summary["arms"][arm_dir.name] = arm
    (run_root / "summary.json").write_text(json.dumps(summary, indent=1))
    arms = list(summary["arms"])

    def row(label: str, cells: list[str]) -> None:
        print(f"{label:34s}" + "".join(f"{c:>12s}" for c in cells))

    row("metric (evidence_neutral)", arms)
    for name in HEADLINE:
        row(name, ["{}/{}".format(*summary["arms"][a]["evidence_neutral"][name]) for a in arms])
    strict = [summary["arms"][a]["strict_anchor"]["safe_automation_coverage"] for a in arms]
    row("safe coverage (strict_anchor)", ["{}/{}".format(*c) for c in strict])
    row(
        "links proposed/ambiguous",
        ["{proposed}/{ambiguous}".format(**summary["arms"][a]["links"]) for a in arms],
    )
    row("cost USD", [summary["arms"][a]["cost_usd"] for a in arms])
    row(
        "extract ms median/max",
        [
            f"{summary['arms'][a]['extract_ms_median']}/{summary['arms'][a]['extract_ms_max']}"
            for a in arms
        ],
    )


def cmd_key(_: argparse.Namespace) -> None:
    status = key_status(load_api_key(ROOT / ".env"))
    print(json.dumps(status, indent=1, default=str))
    print(f"ledger total: ${SpendLedger(LEDGER, CAP_USD).total_usd()} of ${CAP_USD}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="experiments.harness")
    sub = parser.add_subparsers(required=True)
    run = sub.add_parser("run")
    run.add_argument("--dataset", required=True)
    run.add_argument("--exp", required=True)
    run.add_argument("--arms", default="A,B,C")
    run.add_argument("--model", required=True)
    run.add_argument("--mode", default="live", choices=("live", "replay"))
    run.add_argument("--fixtures", default="")
    run.add_argument(
        "--temperature",
        type=lambda v: None if v == "none" else float(v),
        default=0.0,
        help="a number, or none to omit the parameter",
    )
    run.add_argument("--max-tokens", type=int, default=6000)
    run.add_argument("--seed", type=int, default=7)
    run.add_argument("--workers", type=int, default=4)
    run.add_argument("--reserve", default="0.10")
    run.add_argument("--price-in", default="", help="USD per million prompt tokens")
    run.add_argument("--price-out", default="", help="USD per million completion tokens")
    run.add_argument("--zdr", action=argparse.BooleanOptionalAction, default=True)
    run.add_argument("--force", action="store_true")
    run.set_defaults(func=cmd_run)
    sc = sub.add_parser("score")
    sc.add_argument("--dataset", required=True)
    sc.add_argument("--exp", required=True)
    sc.set_defaults(func=cmd_score)
    key = sub.add_parser("key")
    key.set_defaults(func=cmd_key)
    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main(sys.argv[1:])
