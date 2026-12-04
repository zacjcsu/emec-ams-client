"""Checks utils/program_files.py with the reads and Q500 answers TM-2P and TM-3P gave on 2026-12-01 to 03. No Pi:

    .venv/bin/python tests/sim_program_files.py
"""
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from utils.program_files import LOAD_SECONDS, PENDING_SECONDS, ProgramFiles  # noqa: E402

fails = 0


def check(name, ok):
    global fails
    print(("ok   " if ok else "FAIL ") + name)
    fails += not ok


tmp = tempfile.mkdtemp()
read_file, saved_file = os.path.join(tmp, "drive_read"), os.path.join(tmp, "program_files")


def read(name, at, sha=None):
    with open(read_file, "w") as f:
        json.dump({"name": name, "sha256": sha or name + "-sha", "at": at}, f)


def name(files, program):
    return (files.file(program) or {}).get("name")


# TM-3P: MDI, a read, then O000013 named a second later and again on the next polls
f = ProgramFiles(read_file, saved_file)
read("USB/FIX1.nc", 100.0)
f.update("MDI", 100.5, 100.5)
check("MDI takes no read", f.pending and not f.loaded)
f.update("O000013", 101.2, 101.2)
check("not sooner than LOAD_SECONDS", "O000013" not in f.loaded)
f.update("O000013", 103.3, 103.3)
check("the program named after the read gets the file", name(f, "O000013") == "USB/FIX1.nc")
check("with its hash", f.file("O000013")["sha256"] == "USB/FIX1.nc-sha")
check("MDI has no file", f.file("MDI") is None)
check("an O number in the file doesn't matter", f.file("O01001") is None)

# A run later names the same program with no read between: still the same file
f.update(None, None, 400.0)
f.update("O000013", 500.0, 500.0)
check("a rerun keeps the file", name(f, "O000013") == "USB/FIX1.nc")

# TM-2P: the program was already named, a new file loads over it
read("USB/1001.nc", 1000.0)
f.update("O000013", 999.0, 1000.2)
check("an answer from before the read doesn't take it", name(f, "O000013") == "USB/FIX1.nc")
f.update("O000013", 1004.0, 1004.0)
check("the next file replaces it", name(f, "O000013") == "USB/1001.nc")

# Another memory program keeps its own file
read("USB/op2.nc", 2000.0)
f.update("O02020", 2003.5, 2003.5)
check("a second program", name(f, "O02020") == "USB/op2.nc" and name(f, "O000013") == "USB/1001.nc")

# A read no program takes in time wasn't loaded
read("USB/looked.nc", 3000.0)
f.update("MDI", 3001.0, 3001.0)
f.update(None, None, 3000.0 + PENDING_SECONDS + 1)
f.update("O02020", 3200.0, 3200.0)
check("a read left too long goes nowhere", name(f, "O02020") == "USB/op2.nc" and f.pending is None)

# TM-2P: the read comes at Cycle Start, and the control says only busy until the end
read("USB/MainBore1.nc", 5000.0)
f.update(None, None, 5004.0, busy=True)
check("busy runs the read file", name(f, "MDI") is None and (f.file("MDI", busy=True) or {}).get("name") == "USB/MainBore1.nc")
f.update(None, None, 5000.0 + PENDING_SECONDS * 10, busy=True)
check("a long run keeps it", (f.file(None, busy=True) or {}).get("name") == "USB/MainBore1.nc")
f.update("O02020", 5000.0 + PENDING_SECONDS * 10 + 2, 5000.0 + PENDING_SECONDS * 10 + 2)
check("named at the end", name(f, "O02020") == "USB/MainBore1.nc" and f.pending is None)

# Saved across a restart, and the old read isn't taken again
again = ProgramFiles(read_file, saved_file)
check("kept across a restart", name(again, "O000013") == "USB/1001.nc" and name(again, "O02020") == "USB/MainBore1.nc")
again.update("O09990", 4000.0, 4000.0)
check("the last read isn't new after a restart", again.file("O09990") is None)

# An NGC names the file, and never loads a read under a number
ngc = ProgramFiles(os.path.join(tmp, "ngc_read"), os.path.join(tmp, "ngc_saved"))
read_file = os.path.join(tmp, "ngc_read")
read("LOCAL/Operation 1.nc", 100.0)
ngc.update("O00100", 100.0 + LOAD_SECONDS, 103.0, classic=False)
check("an NGC doesn't load a read under a number", ngc.file("O00100") is None)
check("an NGC's file by name", (ngc.file("Operation 1.NC") or {}).get("sha256") == "LOCAL/Operation 1.nc-sha")

print(f"\n{fails} failed" if fails else "\nall passed")
sys.exit(1 if fails else 0)
