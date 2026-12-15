"""Run pytest offline and publish actual outcomes tied to the backend source hash."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

from .run_benchmarks import BACKEND_ROOT, BENCHMARKS_PATH, VERIFICATION_PATH, load_or_run_benchmarks, source_fingerprint


def main() -> int:
    before = source_fingerprint()
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        environment = {**os.environ, "GEMINI_API_KEY": "", "DB_PATH": str(root / "test.db"), "MISSIONS_DIR": str(root / "missions")}
        result = subprocess.run([sys.executable, "-m", "pytest", "-q", f"--junitxml={root / 'results.xml'}"], cwd=BACKEND_ROOT, env=environment)
        cases = []
        if (root / "results.xml").exists():
            for case in ET.parse(root / "results.xml").iter("testcase"):
                status = "failed" if case.find("failure") is not None or case.find("error") is not None else "skipped" if case.find("skipped") is not None else "passed"
                cases.append({"test": case.attrib["name"], "status": status})
        if before != source_fingerprint():
            raise RuntimeError("Backend source changed during verification; rerun the checks.")
        VERIFICATION_PATH.write_text(json.dumps({"source_sha256": before, "generated_at": datetime.now(timezone.utc).isoformat(), "exit_code": result.returncode, "cases": cases}, indent=2), encoding="utf-8")
        results = load_or_run_benchmarks(force=True).model_dump(mode="json")
        BENCHMARKS_PATH.write_text(json.dumps({"source_sha256": before, "results": {**results, "pytest_cases": []}}, indent=1), encoding="utf-8")
        return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
