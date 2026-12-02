"""Card A4. The ONLY code allowed to delete a tour folder. Standard library only."""
import os
import shutil
import stat
import uuid

CONFIRM_PHRASE = "DELETE TOUR"
DELETING_PREFIX = ".deleting-"


def confirm_ok(value):
    """Exact phrase, case-sensitive. Only surrounding spaces are forgiven (phone keyboards add them)."""
    return isinstance(value, str) and value.strip() == CONFIRM_PHRASE


def is_recognized_tour_folder(path):
    return (os.path.isdir(path) and not os.path.islink(path) and
            (os.path.isfile(os.path.join(path, "tour_data.json")) or
             os.path.isfile(os.path.join(path, "tour_info.json"))))


def _make_writable_and_retry(function, path, _exc):
    """Windows: a read-only FILE blocks deletion. POSIX: a read-only parent DIRECTORY does."""
    try:
        for target in (os.path.dirname(path), path):
            if os.path.lexists(target) and not os.path.islink(target):
                os.chmod(target, stat.S_IWRITE | stat.S_IREAD | stat.S_IEXEC)
        function(path)
    except OSError:
        pass


def _rmtree(path):
    if "onexc" in shutil.rmtree.__code__.co_varnames:           # Python 3.12+
        shutil.rmtree(path, onexc=_make_writable_and_retry)
    else:
        shutil.rmtree(path, onerror=lambda f, p, e: _make_writable_and_retry(f, p, e))


def two_phase_remove(path):
    """1) rename to a hidden .deleting-* sibling (atomic; also proves nothing holds the folder open),
    2) delete it. If step 1 fails nothing was changed. If step 2 fails the leftover is hidden from the
    library and finished later by sweep_deleting(). Returns a result dict; never raises for OS errors."""
    parent, name = os.path.split(os.path.realpath(path))
    hidden = os.path.join(parent, f"{DELETING_PREFIX}{uuid.uuid4().hex[:12]}")
    try:
        os.rename(path, hidden)
    except OSError as error:
        return {"ok": False, "stage": "rename", "error": str(error), "leftover": None}
    _rmtree(hidden)
    if os.path.exists(hidden):
        return {"ok": True, "stage": "partial", "error": None, "leftover": os.path.basename(hidden)}
    return {"ok": True, "stage": "done", "error": None, "leftover": None}


def sweep_deleting(tours_dir):
    """Finish interrupted deletions. Returns the names that are still there afterwards."""
    left = []
    try:
        names = os.listdir(tours_dir)
    except OSError:
        return left
    for name in names:
        full = os.path.join(tours_dir, name)
        if name.startswith(DELETING_PREFIX) and os.path.isdir(full) and not os.path.islink(full):
            _rmtree(full)
            if os.path.exists(full):
                left.append(name)
    return left
