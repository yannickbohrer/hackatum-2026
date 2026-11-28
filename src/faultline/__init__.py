"""Faultline: deterministic codebase facts (top-down: artifacts, runtime roles, components); ranking and the LLM
layer come later (ADR 0009)."""


def main() -> None:
    from .cli import main as _main

    _main()
