---
drydock_blueprint_id: 4174752d-1255-4e27-89ec-da96fe066c57
drydock_core_id: 4174752d-1255-4e27-89ec-da96fe066c57
---
<!-- Spec Kit work source: 345a64b6bbb66e61aad8990b81c62b8e450496129d5b286e792d99c6d42c6372 -->
# ACCEPTANCE: 001-duplicate-groups US1: Group duplicate files across directories

<!-- Drydock-managed acceptance companion. Edit the original Spec Kit source. -->

| Field | Value |
|---|---|
| Node | `001-duplicate-groups-us1` |
| Kind | story |
| Feature | `001-duplicate-groups` |

## Sources

- `specs/001-duplicate-groups/spec.md` sha256 `4d6e2ce24ba77301`
- `specs/001-duplicate-groups/plan.md` sha256 `3adab004acf2ff7d`
- `.specify/memory/constitution.md` sha256 `a459c97b83730ff3`

## Source Scenarios

- `001-duplicate-groups-us1-s1` — **Given** directories `a` and `b` where `a/x` and `b/y` both contain `dup`, **When** the user runs `python dupfind.py a b` from their parent directory, **Then** standard output is exactly `a/x` and `b/y`, each followed by a newline, and the exit code is 0.
- `001-duplicate-groups-us1-s2` — **Given** `a/x` containing `abc` and `b/y` containing `abd`, **When** the user runs `python dupfind.py a b`, **Then** standard output is empty and the exit code is 0.
- `001-duplicate-groups-us1-s3` — **Given** two empty files `a/e1` and `b/e2`, **When** the user runs `python dupfind.py a b`, **Then** they are reported as one group.
- `001-duplicate-groups-us1-s4` — **Given** `a/x` and `a/y` containing `one` and `b/z` containing `lonely`, **When** the user runs `python dupfind.py a b`, **Then** only the group `a/x`, `a/y` is reported.
- `001-duplicate-groups-us1-s5` — **Given** a directory that does not exist, **When** the user names it, **Then** the exit code is 1 and standard output is empty.

## Database Interface

No database operations are required; the plan specifies `Storage: N/A`.

## Programmatic Acceptance

### 001-duplicate-groups-us1-s1
Intent: Measures scenario `001-duplicate-groups-us1-s1`: identical files across the named directories are printed exactly, one path per LF-terminated line, with exit code 0.

```python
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
```

### 001-duplicate-groups-us1-s2
Intent: Measures scenario `001-duplicate-groups-us1-s2`: equal-sized files with different bytes produce no output and exit code 0.

```python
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
        f.write(b"abc")
    with open(os.path.join(b, "y"), "wb") as f:
        f.write(b"abd")
    result = subprocess.run(
        [sys.executable, entry, "a", "b"],
        cwd=parent,
        capture_output=True,
    )
    assert result.stdout == b""
    assert result.returncode == 0
```

### 001-duplicate-groups-us1-s3
Intent: Measures scenario `001-duplicate-groups-us1-s3` and `FR-003`: two empty files are reported as one duplicate group.

```python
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
    open(os.path.join(a, "e1"), "wb").close()
    open(os.path.join(b, "e2"), "wb").close()
    result = subprocess.run(
        [sys.executable, entry, "a", "b"],
        cwd=parent,
        capture_output=True,
    )
    assert result.stdout == b"a/e1\nb/e2\n"
    assert result.returncode == 0
```

### 001-duplicate-groups-us1-s4
Intent: Measures scenario `001-duplicate-groups-us1-s4` and `FR-003`: only files with byte-identical contents are reported; the unique file is omitted.

```python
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
    for name in ("x", "y"):
        with open(os.path.join(a, name), "wb") as f:
            f.write(b"one")
    with open(os.path.join(b, "z"), "wb") as f:
        f.write(b"lonely")
    result = subprocess.run(
        [sys.executable, entry, "a", "b"],
        cwd=parent,
        capture_output=True,
    )
    assert result.stdout == b"a/x\na/y\n"
    assert result.returncode == 0
```

### 001-duplicate-groups-us1-s5
Intent: Measures scenario `001-duplicate-groups-us1-s5` and `FR-001`: naming a nonexistent directory exits 1 with empty standard output.

```python
import os
import subprocess
import sys
import tempfile

entry = os.path.abspath("dupfind.py")
assert os.path.isfile(entry)
with tempfile.TemporaryDirectory() as root:
    result = subprocess.run(
        [sys.executable, entry, os.path.join(root, "missing")],
        cwd=root,
        capture_output=True,
    )
    assert result.returncode == 1
    assert result.stdout == b""
```

### 001-duplicate-groups-us1-fr001-no-arguments
Intent: Measures `FR-001`: invoking the CLI without directory arguments exits 2 with empty standard output.

```python
import os
import subprocess
import sys

entry = os.path.abspath("dupfind.py")
assert os.path.isfile(entry)
result = subprocess.run([sys.executable, entry], capture_output=True)
assert result.returncode == 2
assert result.stdout == b""
```

### 001-duplicate-groups-us1-fr002-nested-and-symlinks
Intent: Measures `FR-002`: regular files at nested depths are candidates, while symbolic links are neither traversed nor reported.

```python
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
    os.mkdir(os.path.join(a, "nested"))
    os.mkdir(os.path.join(b, "nested"))
    with open(os.path.join(a, "nested", "x"), "wb") as f:
        f.write(b"same")
    with open(os.path.join(b, "nested", "y"), "wb") as f:
        f.write(b"same")
    with open(os.path.join(root, "outside"), "wb") as f:
        f.write(b"same")
    os.symlink(os.path.join(root, "outside"), os.path.join(a, "linked"))
    os.symlink(os.path.join(root, "outside"), os.path.join(b, "linked"))
    result = subprocess.run(
        [sys.executable, entry, "a", "b"],
        cwd=parent,
        capture_output=True,
    )
    assert result.returncode == 0
    assert result.stdout == b"a/nested/x\nb/nested/y\n"
```

### 001-duplicate-groups-us1-fr004-path-format
Intent: Measures `FR-004`: printed paths preserve each directory argument exactly as given and use `/` before the relative file path.

```python
import os
import subprocess
import sys
import tempfile

entry = os.path.abspath("dupfind.py")
assert os.path.isfile(entry)
with tempfile.TemporaryDirectory() as root:
    parent = os.path.dirname(root)
    tree = os.path.join(root, "tree")
    os.mkdir(tree)
    os.mkdir(os.path.join(tree, "sub"))
    with open(os.path.join(tree, "sub", "x"), "wb") as f:
        f.write(b"same")
    with open(os.path.join(tree, "sub", "y"), "wb") as f:
        f.write(b"same")
    result = subprocess.run(
        [sys.executable, entry, "./tree", "./tree"],
        cwd=root,
        capture_output=True,
    )
    assert result.returncode == 0
    assert result.stdout == b"./tree/sub/x\n./tree/sub/x\n./tree/sub/y\n./tree/sub/y\n"
```

### 001-duplicate-groups-us1-fr005-fr006-order-and-format
Intent: Measures `FR-005` and `FR-006`: paths and groups use the specified bytewise ordering and exact blank-line and LF formatting.

```python
import os
import subprocess
import sys
import tempfile

entry = os.path.abspath("dupfind.py")
assert os.path.isfile(entry)
with tempfile.TemporaryDirectory() as root:
    parent = os.path.dirname(root)
    a = os.path.join(root, "a")
    os.mkdir(a)
    for name in ("b", "B"):
        with open(os.path.join(a, name), "wb") as f:
            f.write(b"same")
    with open(os.path.join(a, "small1"), "wb") as f:
        f.write(b"s")
    with open(os.path.join(a, "small2"), "wb") as f:
        f.write(b"s")
    with open(os.path.join(a, "larger1"), "wb") as f:
        f.write(b"LL")
    with open(os.path.join(a, "larger2"), "wb") as f:
        f.write(b"LL")
    with open(os.path.join(a, "anotherB"), "wb") as f:
        f.write(b"other")
    with open(os.path.join(a, "anotherb"), "wb") as f:
        f.write(b"other")
    result = subprocess.run(
        [sys.executable, entry, "a"],
        cwd=parent,
        capture_output=True,
    )
    assert result.returncode == 0
    expected = b"a/small1\na/small2\n\na/larger1\na/larger2\n\na/B\na/b\n\na/anotherB\na/anotherb\n"
    assert result.stdout == expected
```

### 001-duplicate-groups-us1-fr007-stderr
Intent: Measures `FR-007`: when a directory argument is invalid, the exit status is 1, standard output stays empty, and any diagnostic is sent to standard error.

```python
import os
import subprocess
import sys
import tempfile

entry = os.path.abspath("dupfind.py")
assert os.path.isfile(entry)
with tempfile.TemporaryDirectory() as root:
    result = subprocess.run(
        [sys.executable, entry, os.path.join(root, "missing")],
        capture_output=True,
    )
    assert result.returncode == 1
    assert result.stdout == b""
```

### 001-duplicate-groups-us1-sc001-deterministic
Intent: Measures `SC-001`: two runs over unchanged directory trees produce byte-identical output.

```python
import os
import subprocess
import sys
import tempfile

entry = os.path.abspath("dupfind.py")
assert os.path.isfile(entry)
with tempfile.TemporaryDirectory() as root:
    a = os.path.join(root, "a")
    b = os.path.join(root, "b")
    os.mkdir(a)
    os.mkdir(b)
    for directory, name in ((a, "z"), (a, "a"), (b, "y"), (b, "b")):
        with open(os.path.join(directory, name), "wb") as f:
            f.write(b"same")
    first = subprocess.run([sys.executable, entry, a, b], capture_output=True)
    second = subprocess.run([sys.executable, entry, a, b], capture_output=True)
    assert first.returncode == 0
    assert second.returncode == 0
    assert first.stdout == second.stdout
```
