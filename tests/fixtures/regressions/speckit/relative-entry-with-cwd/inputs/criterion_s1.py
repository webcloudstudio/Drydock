import os
import subprocess
import tempfile

entry = "dupfind.py"
assert os.path.isfile(entry)
with tempfile.TemporaryDirectory() as tmp:
    os.mkdir(os.path.join(tmp, "a"))
    os.mkdir(os.path.join(tmp, "b"))
    with open(os.path.join(tmp, "a", "x"), "wb") as f:
        f.write(b"dup")
    with open(os.path.join(tmp, "b", "y"), "wb") as f:
        f.write(b"dup")
    result = subprocess.run(
        ["python", entry, "a", "b"],
        cwd=tmp,
        capture_output=True,
    )
    assert result.stdout == b"a/x\nb/y\n"
    assert result.returncode == 0
