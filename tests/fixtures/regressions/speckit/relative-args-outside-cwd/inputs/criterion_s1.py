import os
import subprocess
import sys
import tempfile

entry = os.path.abspath("dupfind.py")
assert os.path.isfile(entry)
with tempfile.TemporaryDirectory() as root:
    parent = os.path.dirname(root)
    a = os.path.join(root, "a")
    b = os.path.join(root, "b")
    os.mkdir(a)
    os.mkdir(b)
    with open(os.path.join(a, "x"), "wb") as f:
        f.write(b"dup")
    with open(os.path.join(b, "y"), "wb") as f:
        f.write(b"dup")
    result = subprocess.run(
        [sys.executable, entry, "a", "b"],
        cwd=parent,
        capture_output=True,
    )
    expected = b"a/x\nb/y\n"
    assert result.stdout == expected
    assert result.returncode == 0
