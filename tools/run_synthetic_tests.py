import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
commands = [
    ("01-source-bound-schematics", [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"]),
    ("02-source-value-charts", [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"]),
    ("03-biological-pathway-diagrams", [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"]),
    ("04-apparatus-technical-routes", [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"]),
    ("05-graphical-abstracts", [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"]),
    ("06-paper-to-academic-slides", [sys.executable, "scripts/test_synthetic.py"]),
    ("07-academic-slide-editor", [sys.executable, "scripts/test_synthetic.py"]),
    ("08-research-talk-content", [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"]),
    ("09-slide-template-adapter", [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"]),
]
report = {"schema_version": "1.0", "synthetic_only": True, "status": "passed", "tests": []}
for name, command in commands:
    started = time.monotonic()
    result = subprocess.run(command, cwd=ROOT / name, capture_output=True, text=True, timeout=900)
    item = {"skill": name, "returncode": result.returncode, "seconds": round(time.monotonic() - started, 3), "command": command}
    if result.returncode:
        item["stdout_tail"] = result.stdout[-3000:]
        item["stderr_tail"] = result.stderr[-3000:]
        report["status"] = "failed"
    report["tests"].append(item)
    print(f"{name}: {'PASS' if result.returncode == 0 else 'FAIL'}", flush=True)
(ROOT / "synthetic_test_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"status": report["status"], "skills": len(commands)}, ensure_ascii=False))
raise SystemExit(0 if report["status"] == "passed" else 1)
