#!/usr/bin/env python3
"""Run every test_*.py here; exit 1 when one fails."""
import glob
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
bad = [p for p in sorted(glob.glob(os.path.join(HERE, "test_*.py")))
       if subprocess.run([sys.executable, p]).returncode]
print("run_all: " + ("PASS" if not bad else "FAIL: " + ", ".join(os.path.basename(p) for p in bad)))
sys.exit(1 if bad else 0)
