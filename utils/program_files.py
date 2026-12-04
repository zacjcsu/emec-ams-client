"""Which file from the Pi's USB drive each program in the control's memory came from.

A classic loads a file from the drive into memory under its own program number, whatever the file is called or the
O number in it says. TM-2P names every loaded file O02020 and TM-3P O000013 (2026-12). It reads the file when Cycle
Start is pressed, and answers only "busy" while it runs, so it names the program at a feed hold or at the end. A
program it names at least LOAD_SECONDS after the read gets the file. MDI gets none. Until then, a busy control is
running the read file. A read no program takes within PENDING_SECONDS, outside a run, wasn't loaded. A program keeps
its file until another read goes to it, across restarts.

An NGC names the file itself, so a program with an extension is the last read file of that name.

The drive's service writes each read to drive_reads.LAST_READ_FILE. This runs in the app.
"""
import json
import logging
import os

from utils.drive_reads import LAST_READ_FILE

logger = logging.getLogger("haas")

SAVED_FILE = "data/program_files"
LOAD_SECONDS = 3   # a classic named its loaded program 1 to 4 s after the read. A naming sooner can be the old one
PENDING_SECONDS = 120
NAMED_READS = 200  # reads kept by file name, for an NGC
UNNAMED = {"MDI"}


def _base(name):
    return name.replace("\\", "/").rsplit("/", 1)[-1].casefold()


def _load(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


class ProgramFiles:
    def __init__(self, read_file=LAST_READ_FILE, saved_file=SAVED_FILE):
        self.read_file = read_file
        self.saved_file = saved_file
        saved = _load(saved_file) or {}
        self.loaded = saved.get("loaded") or {}   # program: {"name", "sha256"}
        self.by_name = saved.get("by_name") or {}  # base name: {"name", "sha256"}, for an NGC
        self.pending = saved.get("pending")        # the last read, not yet in a program
        self.last_at = saved.get("last_at") or 0.0

    def _save(self):
        try:
            with open(self.saved_file + ".tmp", "w") as f:
                json.dump({"loaded": self.loaded, "by_name": self.by_name, "pending": self.pending,
                           "last_at": self.last_at}, f)
            os.replace(self.saved_file + ".tmp", self.saved_file)
        except OSError as e:
            logger.info(f"[HAAS] Cannot write {self.saved_file}: {e}")

    def _new_read(self):
        read = _load(self.read_file)
        if not isinstance(read, dict) or not read.get("name") or not isinstance(read.get("at"), (int, float)):
            return None
        if read["at"] <= self.last_at:
            return None
        return read

    def update(self, named, named_at, now, busy=False, classic=True):
        """named is the program the control named in its last answer, or None. named_at is when that answer came and
        now is the time, in epoch seconds. busy is whether the control says it's running. Only a classic loads a read
        under a program number. Returns True if a program got a file."""
        changed = False
        read = self._new_read()
        if read:
            file = {"name": read["name"], "sha256": read.get("sha256")}
            self.pending, self.last_at = dict(file, at=read["at"]), read["at"]
            self.by_name.pop(_base(read["name"]), None)   # newest last
            self.by_name[_base(read["name"])] = file
            while len(self.by_name) > NAMED_READS:
                del self.by_name[next(iter(self.by_name))]
            changed = True
        given = False
        if self.pending and not classic:
            self.pending = None
            changed = True
        if self.pending and named and named not in UNNAMED and "." not in _base(named) \
                and named_at is not None and named_at >= self.pending["at"] + LOAD_SECONDS:
            self.loaded[named] = {"name": self.pending["name"], "sha256": self.pending["sha256"]}
            logger.info(f"[HAAS] {named} is {self.pending['name']}.")
            self.pending = None
            changed = given = True
        elif self.pending and not busy and now - self.pending["at"] > PENDING_SECONDS:
            self.pending = None
            changed = True
        if changed:
            self._save()
        return given

    def file(self, program, busy=False):
        """{"name", "sha256"} of the drive file the program came from, or None. While busy, the read the control
        hasn't named yet."""
        if busy and self.pending:
            return {"name": self.pending["name"], "sha256": self.pending["sha256"]}
        if not program or program in UNNAMED:
            return None
        if "." in _base(program):
            return self.by_name.get(_base(program))
        return self.loaded.get(program)
