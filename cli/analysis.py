"""CLI analisa semantic model: ukuran kolom + pemakaian di semua report.

Contoh:

    python analyze_semantic_model.py --workspace-id <ws> --dataset-id <ds>
    python analyze_semantic_model.py --workspace-id <ws> --dataset-id <ds> --list-reports
    python analyze_semantic_model.py --workspace-id <ws> --dataset-id <ds> --refresh --max-reports 20
"""

from __future__ import annotations

import argparse
import sys

from core.auth import ServicePrincipal
from core.errors import ExtractionError
from core.best_practice import build_best_practice
from core.model_health import build_health
from core.requests import AnalysisRequest
from core.analysis_workbook import write_workbook
from core.paths import outputs_dir
from core.usage_service import (
    analyze_dataset,
    discover_reports,
    format_bytes,
    output_file_name,
)
from core.workspace_directory import resolve_names


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Analyze a Power BI Service semantic model: column sizes (DMV), "
            "usage across all reports using the dataset, and a safe-to-remove verdict."
        ),
        allow_abbrev=False,
    )
    parser.add_argument("--workspace-id", required=True, help="Workspace ID (GUID).")
    parser.add_argument("--dataset-id", required=True, help="Semantic model ID (GUID).")
    parser.add_argument(
        "--workspace-name",
        help="Workspace name (default: resolved live from Power BI REST).",
    )
    parser.add_argument(
        "--dataset-name",
        help="Semantic model name (default: resolved live from Power BI REST).",
    )
    parser.add_argument("--out", help="Output workbook path (default: Analysis_<name>_<id8>.xlsx).")
    parser.add_argument(
        "--workspace-only",
        action="store_true",
        help=(
            "Only reports in the dataset workspace (filter the Fabric downstream "
            "relations by workspace)."
        ),
    )
    parser.add_argument("--refresh", action="store_true", help="Force download of all report definitions.")
    parser.add_argument(
        "--model-only",
        action="store_true",
        help=(
            "Analyze model metadata only (columns, sizes, measures, relationships, M). "
            "Reports are not downloaded; unreferenced columns become 'Needs review'."
        ),
    )
    parser.add_argument("--max-reports", type=int, help="Maximum number of new reports scanned per run.")
    parser.add_argument(
        "--scan-workers",
        type=int,
        default=2,
        help=(
            "Number of report definitions downloaded concurrently (1-4, default 2). "
            "Falls back to 1 when Fabric returns 429."
        ),
    )
    parser.add_argument("--list-reports", action="store_true", help="Only list reports using the dataset.")
    return parser.parse_args(argv)


def _names(args: argparse.Namespace, principal: ServicePrincipal) -> tuple[str, str]:
    workspace_name = str(args.workspace_name or "").strip()
    dataset_name = str(args.dataset_name or "").strip()
    if workspace_name and dataset_name:
        return workspace_name, dataset_name
    try:
        live_workspace, live_dataset = resolve_names(
            principal, args.workspace_id, args.dataset_id
        )
    except ExtractionError as exc:
        raise ExtractionError(
            f"{exc} Provide --workspace-name and --dataset-name explicitly "
            "if this identity cannot list workspaces."
        ) from exc
    return workspace_name or live_workspace, dataset_name or live_dataset


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        principal = ServicePrincipal.from_env()
        principal.validate()
        workspace_name, dataset_name = _names(args, principal)
        request = AnalysisRequest(
            workspace_id=args.workspace_id,
            dataset_id=args.dataset_id,
            workspace_name=workspace_name,
            dataset_name=dataset_name,
            output=args.out,
            include_other_workspaces=not args.workspace_only,
            include_reports=not args.model_only,
            refresh=args.refresh,
            max_reports=args.max_reports,
            scan_workers=args.scan_workers,
        )

        if args.list_reports:
            discovery = discover_reports(
                principal,
                dataset_id=request.dataset_id,
                workspace_id=request.workspace_id,
                include_other_workspaces=request.include_other_workspaces,
                log=print,
            )
            print(f"List source    : {discovery.method}")
            print(f"Report count   : {len(discovery.entries)}")
            for index, entry in enumerate(discovery.entries, start=1):
                status = "" if entry.supported else "  [not analyzed]"
                print(
                    f"  {index:3d}. {entry.label}  {entry.report_format or '?'}"
                    f"{status}"
                )
            for note in discovery.notes:
                print(f"NOTE: {note}")
            return 0 if discovery.complete else 1

        result = analyze_dataset(
            **request.to_run_kwargs(),
            principal=principal,
            log=print,
            progress=lambda index, total, name: print(
                f"  scanning {index}/{total}: {name}"
            ),
        )
        target = request.output or (
            outputs_dir() / output_file_name(dataset_name, request.dataset_id)
        )
        path = write_workbook(result, target)

        print()
        print(f"Model size        : {format_bytes(result.dataset_bytes)}")
        print(f"Columns           : {len(result.columns)}")
        print(f"Unused            : {len(result.unused)} ({format_bytes(result.unused_bytes)})")
        for status, count in sorted(result.status_counts.items()):
            print(f"  {status:<24}: {count}")
        print(f"Report coverage   : {result.coverage} ({result.method})")
        health = build_health(result)
        print(
            "Health            : "
            f"{health['counts']['critical']} critical · "
            f"{health['counts']['warning']} warning · "
            f"{health['counts']['info']} info"
        )
        best_practice = build_best_practice(result)
        print(
            "Best practice     : "
            f"score {best_practice.get('score', 0)} · "
            f"{best_practice.get('verdict', '-')} · "
            f"{best_practice.get('evaluated', 0)}/"
            f"{best_practice.get('rule_count', 0)} rules evaluated"
        )
        print(f"Workbook          : {path}")
        return 0
    except ExtractionError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
