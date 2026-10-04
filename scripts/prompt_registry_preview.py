"""Owner-only inspection command for the S5A-T07 prompt registry.

This command is read-only and never invokes a provider. Normal application
logs still expose only prompt identity and hash; raw text is printed here
only because the owner explicitly requested ``show-prompt``.
"""

from __future__ import annotations

import argparse
import sys

from compute_worker.domain.prompt_registry import PromptRegistry


def _list_prompts(registry: PromptRegistry) -> int:
    """Print safe prompt identity metadata for every workflow state."""

    print("S5A-T07 prompt registry status=PASS")
    for prompt in registry.all():
        print(
            f"{prompt.state}: id={prompt.prompt_id} "
            f"version={prompt.prompt_version} hash={prompt.prompt_hash}"
        )
    return 0


def _show_prompt(registry: PromptRegistry, key: str) -> int:
    """Print one complete prompt bundle for explicit owner review."""

    try:
        prompt = registry.get(key)
    except KeyError as exc:
        print(f"S5A-T07 status=FAIL reason={exc}")
        return 1

    print(f"S5A-T07 prompt state={prompt.state}")
    print(f"prompt_id: {prompt.prompt_id}")
    print(f"prompt_version: {prompt.prompt_version}")
    print(f"prompt_hash: {prompt.prompt_hash}")
    print("prompt_bundle:")
    for field_name, value in prompt.to_dict().items():
        if field_name in {"state", "prompt_id", "prompt_version"}:
            continue
        print(f"  {field_name}: {value}")
    print("provider_call: none")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Parse and execute a read-only registry inspection command."""

    parser = argparse.ArgumentParser(description="Sprint 5A prompt registry inspection")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("list", help="list prompt IDs, versions, and hashes")
    show = subparsers.add_parser("show-prompt", help="show one prompt bundle for owner review")
    show.add_argument(
        "--state",
        required=True,
        help="prompt ID or owner state, e.g. report.write_report",
    )
    args = parser.parse_args(argv)
    registry = PromptRegistry()
    if args.command == "list":
        return _list_prompts(registry)
    return _show_prompt(registry, args.state)


if __name__ == "__main__":
    sys.exit(main())
