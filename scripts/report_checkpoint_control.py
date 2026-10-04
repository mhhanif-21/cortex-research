"""Owner terminal controls for durable checkpoints.

The command reads/writes only private checkpoint metadata. Mutating control
operations require explicit confirmation because the eventual Worker action
may consume provider quota. Raw prompts, paper text, provider responses, and
chain-of-thought are never printed by this command.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from uuid import UUID

from compute_worker.domain.report_checkpoint import (
    CheckpointCorruptError,
    CheckpointMissingError,
    CheckpointVersionMismatchError,
)
from compute_worker.integration.filesystem_checkpoint_store import FilesystemCheckpointStore
from compute_worker.service.report_checkpoint_control import (
    CONTROL_STATES,
    CheckpointControlError,
    CheckpointControlService,
    ConfirmationRequiredError,
)


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--checkpoint-ref", required=True, help="opaque private checkpoint URI")
    parser.add_argument("--expected-job-id", type=UUID, help="optional scope assertion")
    parser.add_argument("--expected-tenant-id", type=UUID, help="optional scope assertion")
    parser.add_argument("--expected-user-id", type=UUID, help="optional scope assertion")


def _parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="S5A-T09 durable checkpoint controls")
    subparsers = parser.add_subparsers(dest="command", required=True)
    resume = subparsers.add_parser("resume")
    _add_common(resume)
    restart = subparsers.add_parser("restart-report")
    _add_common(restart)
    restart.add_argument(
        "--confirm",
        action="store_true",
        help="confirm that the control may continue provider work",
    )
    rerun = subparsers.add_parser("rerun-state")
    _add_common(rerun)
    rerun.add_argument(
        "--state",
        required=True,
        choices=CONTROL_STATES,
        help="state identifier to rerun",
    )
    rerun.add_argument("--confirm", action="store_true")
    for name in ("show-input", "show-output", "show-prompt"):
        command = subparsers.add_parser(name)
        _add_common(command)
    return parser.parse_args(argv)


def _scope(args: argparse.Namespace) -> dict[str, UUID | None]:
    return {
        "expected_job_id": args.expected_job_id,
        "expected_tenant_id": args.expected_tenant_id,
        "expected_user_id": args.expected_user_id,
    }


def _print_plan(plan: object) -> None:
    print(
        f"S5A-T09 command={plan.operation} status={plan.status} "
        f"checkpoint_ref={plan.checkpoint_ref} original_run_id={plan.original_run_id} "
        f"run_id={plan.run_id} job_id={plan.job_id} "
        f"parent_run_id={plan.parent_run_id or '-'} current_node={plan.current_node} "
        f"next_node={plan.next_node or '-'} rerun_from_state={plan.rerun_from_state or '-'} "
        f"parent_call_id={plan.parent_call_id or '-'}"
    )


async def _run(args: argparse.Namespace) -> int:
    if os.getenv("TERMINAL_EXECUTION_BOUNDARY", "").lower() != "docker":
        print("S5A-T09 status=BLOCKED reason=run through Docker with TERMINAL_EXECUTION_BOUNDARY=docker")
        return 2
    try:
        service = CheckpointControlService(FilesystemCheckpointStore.from_environment())
        if args.command == "resume":
            plan = await service.resume(args.checkpoint_ref, **_scope(args))
            _print_plan(plan)
            return 0
        if args.command == "restart-report":
            plan = await service.restart_report(
                args.checkpoint_ref, confirmed=args.confirm, **_scope(args)
            )
            _print_plan(plan)
            return 0
        if args.command == "rerun-state":
            plan = await service.rerun_state(
                args.checkpoint_ref,
                args.state,
                confirmed=args.confirm,
                **_scope(args),
            )
            _print_plan(plan)
            return 0
        metadata = await service.show(args.checkpoint_ref, args.command, **_scope(args))
        print("S5A-T09 command={} status=ready".format(args.command))
        for key in (
            "checkpoint_ref",
            "run_id",
            "job_id",
            "parent_run_id",
            "current_node",
            "next_node",
            "checkpoint_seq",
            "source_ref",
            "input_ref",
            "output_ref",
            "input_hash",
            "output_hash",
            "prompt_id",
            "prompt_version",
            "prompt_hash",
            "schema_id",
            "schema_version",
            "model_version",
            "validation_status",
            "validation_finding_codes",
            "evidence_refs",
            "call_ids",
            "parent_call_id",
        ):
            print(f"{key}={metadata.get(key) or '-'}")
        return 0
    except ConfirmationRequiredError:
        print("S5A-T09 status=BLOCKED reason=explicit --confirm is required")
        return 2
    except CheckpointMissingError:
        print("S5A-T09 status=FAIL reason=CHECKPOINT_MISSING")
        return 1
    except CheckpointCorruptError:
        print("S5A-T09 status=FAIL reason=CHECKPOINT_CORRUPT")
        return 1
    except CheckpointVersionMismatchError:
        print("S5A-T09 status=FAIL reason=CHECKPOINT_SCHEMA_MISMATCH")
        return 1
    except CheckpointControlError as exc:
        # Emit typed/sanitized reason only; never emit exception details.
        print(f"S5A-T09 status=FAIL reason={type(exc).__name__}")
        return 1
    except Exception:
        print("S5A-T09 status=FAIL reason=CONTROL_ERROR")
        return 1


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(_run(_parse(argv)))


if __name__ == "__main__":
    sys.exit(main())
