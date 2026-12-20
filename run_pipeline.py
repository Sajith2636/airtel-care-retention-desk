"""Rebuild all 51 result files from the instructor fixtures and run the required tests."""

import subprocess
import sys

from common import OUTPUTS, ROOT

SCRIPTS = (
    "part_a_ingest.py", "part_a_clean.py", "build_db.py", "run_queries.py", "part_b_reconcile.py", "part_c_stats.py",
    "part_d_model.py", "part_e_extract.py", "rag.py", "guards.py", "part_e_queue.py",
)


def run():
    for script in SCRIPTS:
        print(f"Running {script}", flush=True)
        subprocess.run([sys.executable, "-B", script], cwd=ROOT, check=True)
    for name in ("charts", "app"):
        args = [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", f"tests/test_{name}.py"]
        result = subprocess.run(args, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                encoding="utf-8", errors="replace")
        print(result.stdout, end="")
        (OUTPUTS / f"pytest_{name}.txt").write_text(result.stdout, encoding="utf-8")
        result.check_returncode()


if __name__ == "__main__":
    run()
