import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))


def pytest_terminal_summary(terminalreporter):
    from test_harness import RESULTS

    m, d = RESULTS["mutants"], RESULTS["decoys"]
    if m or d:
        terminalreporter.write_sep("=", "mutation harness")
        terminalreporter.write_line(
            f"{sum(m.values())}/{len(m)} mutants killed · {sum(d.values())}/{len(d)} decoys rejected")
        for k, v in sorted(m.items()):
            terminalreporter.write_line(f"  mutant {k:16s} {'killed' if v else 'SURVIVED'}")
        for k, v in sorted(d.items()):
            terminalreporter.write_line(f"  decoy  {k:16s} {'rejected' if v else 'LEAKED'}")
