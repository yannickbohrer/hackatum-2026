"""Faultline: deterministic codebase facts, fused and ranked; an LLM explains only the top findings."""


def main() -> None:
    from .cli import main as _main

    _main()
