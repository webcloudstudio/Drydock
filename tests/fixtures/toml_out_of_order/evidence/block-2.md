# Evidence: Block 2 · Service (block-2)

- block type: block
- date: 2026-11-20
- resulting state: closed/failed
- story points (combined assembled cost): 10958
- execution id: 20261121.014219.720Z-e955f003

## Stories built
- Stdin, tagged JSON, diagnostic-stream, and exit-status contract. (decoder-contract) [story]

## Acceptance tooling authorization
- FEATURE-DecoderContract.md#675a0dac-d797-5cc5-8756-71bd82f5a1a0: executable=go; scope=test; authorization=existing Target environment
- FEATURE-DecoderContract.md#b9b1c0a9-4878-57af-b1e4-abae9db79fc3: executable=go; scope=test; authorization=existing Target environment
- FEATURE-DecoderContract.md#ead048ac-fd47-51d9-9280-3f2cb89f90f0: executable=go; scope=test; authorization=existing Target environment
- FEATURE-DecoderContract.md#ddffabf8-cc92-542c-aed4-5b446dd4484e: executable=go; scope=test; authorization=existing Target environment
- FEATURE-DecoderContract.md#47ecffec-eab2-5fea-b40c-21a493ec8c88: executable=go; scope=test; authorization=existing Target environment
- FEATURE-DecoderContract.md#026cabc8-964b-5b4f-bf35-514bb7dc5ff7: executable=go; scope=test; authorization=existing Target environment
- FEATURE-DecoderContract.md#fa78dac0-1106-5d0c-b661-34a967a0aaa0: executable=go; scope=test; authorization=existing Target environment
- FEATURE-DecoderContract.md#e425f908-bdb4-573d-a0e6-0ed52d79c611: executable=go; scope=test; authorization=existing Target environment
- FEATURE-DecoderContract.md#e425f908-bdb4-573d-a0e6-0ed52d79c611: executable=python3; scope=test; authorization=existing Target environment

## Stacked context
- stack: go_compact.md (SP 3479)
- compass: COMPASS.md (SP 910)
- implements: FEATURE-DecoderContract.md (SP 2999)
- context: ARCHITECTURE.md (SP 1833)
- stack: common_compact.md (SP 1653)

## Build directory changes
- cmd/toml-decoder/main.go
- cmd/toml-decoder/run.go
- cmd/toml-decoder/run_test.go
- internal/toml/decode.go
- internal/toml/value.go
- internal/toml/value_test.go
- toml-decoder

## Pre-build acceptance observation
- RED: 675a0dac-d797-5cc5-8756-71bd82f5a1a0 (FEATURE-DecoderContract.md)
  intent: Valid TOML on stdin yields the tagged JSON form on stdout, an empty stderr, and a successful exit.
  return code: 1
  stderr:
    --- drydock: values at failure ---
      s = ''
    --- drydock: end values ---
    Traceback (most recent call last):
      File "675a0dac-d797-5cc5-8756-71bd82f5a1a0.py", line 15, in <module>
        assert json.loads(out) == expected
               ^^^^^^^^^^^^^^^
      File "/home/barlo/.local/share/uv/python/cpython-3.12.13-linux-x86_64-gnu/lib/python3.12/json/__init__.py", line 346, in loads
        return _default_decoder.decode(s)
               ^^^^^^^^^^^^^^^^^^^^^^^^^^
      File "/home/barlo/.local/share/uv/python/cpython-3.12.13-linux-x86_64-gnu/lib/python3.12/json/decoder.py", line 338, in decode
        obj, end = self.raw_decode(s, idx=_w(s, 0).end())
                   ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
      File "/home/barlo/.local/share/uv/python/cpython-3.12.13-linux-x86_64-gnu/lib/python3.12/json/decoder.py", line 356, in raw_decode
        raise JSONDecodeError("Expecting value", s, err.value) from None
    json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)
- RED: b9b1c0a9-4878-57af-b1e4-abae9db79fc3 (FEATURE-DecoderContract.md)
  intent: Malformed TOML on stdin yields a diagnostic on stderr, nothing on stdout, and the failure exit status.
  return code: 1
  stderr:
    --- drydock: values at failure ---
      code = 0
      EXIT_FAILURE = 1
      out = ''
      err = ''
    --- drydock: end values ---
    Traceback (most recent call last):
      File "b9b1c0a9-4878-57af-b1e4-abae9db79fc3.py", line 9, in <module>
        assert code == EXIT_FAILURE, (code, out, err)
               ^^^^^^^^^^^^^^^^^^^^
    AssertionError: (0, '', '')
- RED: ead048ac-fd47-51d9-9280-3f2cb89f90f0 (FEATURE-DecoderContract.md)
  intent: An empty document decodes to an empty top-level table, serialized as an empty JSON object.
  return code: 1
  stderr:
    --- drydock: values at failure ---
      s = ''
    --- drydock: end values ---
    Traceback (most recent call last):
      File "ead048ac-fd47-51d9-9280-3f2cb89f90f0.py", line 12, in <module>
        assert json.loads(out) == expected
               ^^^^^^^^^^^^^^^
      File "/home/barlo/.local/share/uv/python/cpython-3.12.13-linux-x86_64-gnu/lib/python3.12/json/__init__.py", line 346, in loads
        return _default_decoder.decode(s)
               ^^^^^^^^^^^^^^^^^^^^^^^^^^
      File "/home/barlo/.local/share/uv/python/cpython-3.12.13-linux-x86_64-gnu/lib/python3.12/json/decoder.py", line 338, in decode
        obj, end = self.raw_decode(s, idx=_w(s, 0).end())
                   ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
      File "/home/barlo/.local/share/uv/python/cpython-3.12.13-linux-x86_64-gnu/lib/python3.12/json/decoder.py", line 356, in raw_decode
        raise JSONDecodeError("Expecting value", s, err.value) from None
    json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)
- RED: ddffabf8-cc92-542c-aed4-5b446dd4484e (FEATURE-DecoderContract.md)
  intent: A standard table encodes as a nested JSON object whose leaves are tagged values.
  return code: 1
  stderr:
    --- drydock: values at failure ---
      s = ''
    --- drydock: end values ---
    Traceback (most recent call last):
      File "ddffabf8-cc92-542c-aed4-5b446dd4484e.py", line 15, in <module>
        assert json.loads(out) == expected
               ^^^^^^^^^^^^^^^
      File "/home/barlo/.local/share/uv/python/cpython-3.12.13-linux-x86_64-gnu/lib/python3.12/json/__init__.py", line 346, in loads
        return _default_decoder.decode(s)
               ^^^^^^^^^^^^^^^^^^^^^^^^^^
      File "/home/barlo/.local/share/uv/python/cpython-3.12.13-linux-x86_64-gnu/lib/python3.12/json/decoder.py", line 338, in decode
        obj, end = self.raw_decode(s, idx=_w(s, 0).end())
                   ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
      File "/home/barlo/.local/share/uv/python/cpython-3.12.13-linux-x86_64-gnu/lib/python3.12/json/decoder.py", line 356, in raw_decode
        raise JSONDecodeError("Expecting value", s, err.value) from None
    json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)
- RED: 47ecffec-eab2-5fea-b40c-21a493ec8c88 (FEATURE-DecoderContract.md)
  intent: An array encodes as a JSON array whose elements are individually tagged, in source order.
  return code: 1
  stderr:
    --- drydock: values at failure ---
      s = ''
    --- drydock: end values ---
    Traceback (most recent call last):
      File "47ecffec-eab2-5fea-b40c-21a493ec8c88.py", line 15, in <module>
        assert json.loads(out) == expected
               ^^^^^^^^^^^^^^^
      File "/home/barlo/.local/share/uv/python/cpython-3.12.13-linux-x86_64-gnu/lib/python3.12/json/__init__.py", line 346, in loads
        return _default_decoder.decode(s)
               ^^^^^^^^^^^^^^^^^^^^^^^^^^
      File "/home/barlo/.local/share/uv/python/cpython-3.12.13-linux-x86_64-gnu/lib/python3.12/json/decoder.py", line 338, in decode
        obj, end = self.raw_decode(s, idx=_w(s, 0).end())
                   ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
      File "/home/barlo/.local/share/uv/python/cpython-3.12.13-linux-x86_64-gnu/lib/python3.12/json/decoder.py", line 356, in raw_decode
        raise JSONDecodeError("Expecting value", s, err.value) from None
    json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)
- RED: 026cabc8-964b-5b4f-bf35-514bb7dc5ff7 (FEATURE-DecoderContract.md)
  intent: A boolean encodes as a tagged bool whose value is the lowercase word.
  return code: 1
  stderr:
    --- drydock: values at failure ---
      s = ''
    --- drydock: end values ---
    Traceback (most recent call last):
      File "026cabc8-964b-5b4f-bf35-514bb7dc5ff7.py", line 14, in <module>
        assert json.loads(out) == expected
               ^^^^^^^^^^^^^^^
      File "/home/barlo/.local/share/uv/python/cpython-3.12.13-linux-x86_64-gnu/lib/python3.12/json/__init__.py", line 346, in loads
        return _default_decoder.decode(s)
               ^^^^^^^^^^^^^^^^^^^^^^^^^^
      File "/home/barlo/.local/share/uv/python/cpython-3.12.13-linux-x86_64-gnu/lib/python3.12/json/decoder.py", line 338, in decode
        obj, end = self.raw_decode(s, idx=_w(s, 0).end())
                   ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
      File "/home/barlo/.local/share/uv/python/cpython-3.12.13-linux-x86_64-gnu/lib/python3.12/json/decoder.py", line 356, in raw_decode
        raise JSONDecodeError("Expecting value", s, err.value) from None
    json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)
- RED: fa78dac0-1106-5d0c-b661-34a967a0aaa0 (FEATURE-DecoderContract.md)
  intent: An empty array encodes as an empty JSON array.
  return code: 1
  stderr:
    --- drydock: values at failure ---
      s = ''
    --- drydock: end values ---
    Traceback (most recent call last):
      File "fa78dac0-1106-5d0c-b661-34a967a0aaa0.py", line 12, in <module>
        assert json.loads(out) == expected
               ^^^^^^^^^^^^^^^
      File "/home/barlo/.local/share/uv/python/cpython-3.12.13-linux-x86_64-gnu/lib/python3.12/json/__init__.py", line 346, in loads
        return _default_decoder.decode(s)
               ^^^^^^^^^^^^^^^^^^^^^^^^^^
      File "/home/barlo/.local/share/uv/python/cpython-3.12.13-linux-x86_64-gnu/lib/python3.12/json/decoder.py", line 338, in decode
        obj, end = self.raw_decode(s, idx=_w(s, 0).end())
                   ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
      File "/home/barlo/.local/share/uv/python/cpython-3.12.13-linux-x86_64-gnu/lib/python3.12/json/decoder.py", line 356, in raw_decode
        raise JSONDecodeError("Expecting value", s, err.value) from None
    json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)
- RED: e425f908-bdb4-573d-a0e6-0ed52d79c611 (FEATURE-DecoderContract.md)
  intent: The governed contract gate for the decoder boundary passes for valid input and for malformed input.
  return code: 1
  stderr:
    Traceback (most recent call last):
      File "<stdin>", line 5, in <module>
      File "/home/barlo/.local/share/uv/python/cpython-3.12.13-linux-x86_64-gnu/lib/python3.12/json/__init__.py", line 293, in load
        return loads(fp.read(),
               ^^^^^^^^^^^^^^^^
      File "/home/barlo/.local/share/uv/python/cpython-3.12.13-linux-x86_64-gnu/lib/python3.12/json/__init__.py", line 346, in loads
        return _default_decoder.decode(s)
               ^^^^^^^^^^^^^^^^^^^^^^^^^^
      File "/home/barlo/.local/share/uv/python/cpython-3.12.13-linux-x86_64-gnu/lib/python3.12/json/decoder.py", line 338, in decode
        obj, end = self.raw_decode(s, idx=_w(s, 0).end())
                   ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
      File "/home/barlo/.local/share/uv/python/cpython-3.12.13-linux-x86_64-gnu/lib/python3.12/json/decoder.py", line 356, in raw_decode
        raise JSONDecodeError("Expecting value", s, err.value) from None
    json.decoder.JSONDecodeError: Expecting value: line 1 column 1 (char 0)
    
    --- drydock: values at failure ---
      result = CompletedProcess(args=['sh', 'sources/stage_contract.sh', 'decoder'], returncode=1, stdout='', stderr='Traceback (most recent call last):\n  File "<stdin>", line 5, in <module>\n  File "/home/barlo/.local/share/uv/python/cpython-3.12.13-linux-x86_64-gnu/lib/python3.12/json/__init__.py", line 293, in load\n    return loads(fp.read(),\n           ^^^^^^^^^^^^^^^^\n  File "/home/barlo/.local/share/uv… (+692 chars)
    --- drydock: end values ---
    Traceback (most recent call last):
      File "e425f908-bdb4-573d-a0e6-0ed52d79c611.py", line 10, in <module>
        assert result.returncode == 0, result.returncode
               ^^^^^^^^^^^^^^^^^^^^^^
    AssertionError: 1

## Post-build programmatic acceptance
- FAIL: 675a0dac-d797-5cc5-8756-71bd82f5a1a0 (FEATURE-DecoderContract.md)
  intent: Valid TOML on stdin yields the tagged JSON form on stdout, an empty stderr, and a successful exit.
  target interpreter: /home/barlo/.local/share/uv/tools/drydock-sdd/bin/python3
  provisioning: not required
  return code: 1
  stderr:
    toml-decoder: decode: parser not built: TOML grammar is provided by a later build block
    
    --- drydock: values at failure ---
      code = 1
      EXIT_OK = 0
      out = ''
      err = 'toml-decoder: decode: parser not built: TOML grammar is provided by a later build block\n'
    --- drydock: end values ---
    Traceback (most recent call last):
      File "675a0dac-d797-5cc5-8756-71bd82f5a1a0.py", line 13, in <module>
        assert code == EXIT_OK, (code, out, err)
               ^^^^^^^^^^^^^^^
    AssertionError: (1, '', 'toml-decoder: decode: parser not built: TOML grammar is provided by a later build block\n')
- PASS: b9b1c0a9-4878-57af-b1e4-abae9db79fc3 (FEATURE-DecoderContract.md)
  intent: Malformed TOML on stdin yields a diagnostic on stderr, nothing on stdout, and the failure exit status.
  target interpreter: /home/barlo/.local/share/uv/tools/drydock-sdd/bin/python3
  provisioning: not required
  return code: 0
  stderr:
    toml-decoder: decode: parser not built: TOML grammar is provided by a later build block
- FAIL: ead048ac-fd47-51d9-9280-3f2cb89f90f0 (FEATURE-DecoderContract.md)
  intent: An empty document decodes to an empty top-level table, serialized as an empty JSON object.
  target interpreter: /home/barlo/.local/share/uv/tools/drydock-sdd/bin/python3
  provisioning: not required
  return code: 1
  stderr:
    toml-decoder: decode: parser not built: TOML grammar is provided by a later build block
    
    --- drydock: values at failure ---
      code = 1
      EXIT_OK = 0
      out = ''
      err = 'toml-decoder: decode: parser not built: TOML grammar is provided by a later build block\n'
    --- drydock: end values ---
    Traceback (most recent call last):
      File "ead048ac-fd47-51d9-9280-3f2cb89f90f0.py", line 11, in <module>
        assert code == EXIT_OK, (code, out, err)
               ^^^^^^^^^^^^^^^
    AssertionError: (1, '', 'toml-decoder: decode: parser not built: TOML grammar is provided by a later build block\n')
- FAIL: ddffabf8-cc92-542c-aed4-5b446dd4484e (FEATURE-DecoderContract.md)
  intent: A standard table encodes as a nested JSON object whose leaves are tagged values.
  target interpreter: /home/barlo/.local/share/uv/tools/drydock-sdd/bin/python3
  provisioning: not required
  return code: 1
  stderr:
    toml-decoder: decode: parser not built: TOML grammar is provided by a later build block
    
    --- drydock: values at failure ---
      code = 1
      EXIT_OK = 0
      out = ''
      err = 'toml-decoder: decode: parser not built: TOML grammar is provided by a later build block\n'
    --- drydock: end values ---
    Traceback (most recent call last):
      File "ddffabf8-cc92-542c-aed4-5b446dd4484e.py", line 14, in <module>
        assert code == EXIT_OK, (code, out, err)
               ^^^^^^^^^^^^^^^
    AssertionError: (1, '', 'toml-decoder: decode: parser not built: TOML grammar is provided by a later build block\n')
- FAIL: 47ecffec-eab2-5fea-b40c-21a493ec8c88 (FEATURE-DecoderContract.md)
  intent: An array encodes as a JSON array whose elements are individually tagged, in source order.
  target interpreter: /home/barlo/.local/share/uv/tools/drydock-sdd/bin/python3
  provisioning: not required
  return code: 1
  stderr:
    toml-decoder: decode: parser not built: TOML grammar is provided by a later build block
    
    --- drydock: values at failure ---
      code = 1
      EXIT_OK = 0
      out = ''
      err = 'toml-decoder: decode: parser not built: TOML grammar is provided by a later build block\n'
    --- drydock: end values ---
    Traceback (most recent call last):
      File "47ecffec-eab2-5fea-b40c-21a493ec8c88.py", line 14, in <module>
        assert code == EXIT_OK, (code, out, err)
               ^^^^^^^^^^^^^^^
    AssertionError: (1, '', 'toml-decoder: decode: parser not built: TOML grammar is provided by a later build block\n')
- FAIL: 026cabc8-964b-5b4f-bf35-514bb7dc5ff7 (FEATURE-DecoderContract.md)
  intent: A boolean encodes as a tagged bool whose value is the lowercase word.
  target interpreter: /home/barlo/.local/share/uv/tools/drydock-sdd/bin/python3
  provisioning: not required
  return code: 1
  stderr:
    toml-decoder: decode: parser not built: TOML grammar is provided by a later build block
    
    --- drydock: values at failure ---
      code = 1
      EXIT_OK = 0
      out = ''
      err = 'toml-decoder: decode: parser not built: TOML grammar is provided by a later build block\n'
    --- drydock: end values ---
    Traceback (most recent call last):
      File "026cabc8-964b-5b4f-bf35-514bb7dc5ff7.py", line 13, in <module>
        assert code == EXIT_OK, (code, out, err)
               ^^^^^^^^^^^^^^^
    AssertionError: (1, '', 'toml-decoder: decode: parser not built: TOML grammar is provided by a later build block\n')
- FAIL: fa78dac0-1106-5d0c-b661-34a967a0aaa0 (FEATURE-DecoderContract.md)
  intent: An empty array encodes as an empty JSON array.
  target interpreter: /home/barlo/.local/share/uv/tools/drydock-sdd/bin/python3
  provisioning: not required
  return code: 1
  stderr:
    toml-decoder: decode: parser not built: TOML grammar is provided by a later build block
    
    --- drydock: values at failure ---
      code = 1
      EXIT_OK = 0
      out = ''
      err = 'toml-decoder: decode: parser not built: TOML grammar is provided by a later build block\n'
    --- drydock: end values ---
    Traceback (most recent call last):
      File "fa78dac0-1106-5d0c-b661-34a967a0aaa0.py", line 11, in <module>
        assert code == EXIT_OK, (code, out, err)
               ^^^^^^^^^^^^^^^
    AssertionError: (1, '', 'toml-decoder: decode: parser not built: TOML grammar is provided by a later build block\n')
- FAIL: e425f908-bdb4-573d-a0e6-0ed52d79c611 (FEATURE-DecoderContract.md)
  intent: The governed contract gate for the decoder boundary passes for valid input and for malformed input.
  target interpreter: /home/barlo/.local/share/uv/tools/drydock-sdd/bin/python3
  provisioning: not required
  return code: 1
  stderr:
    --- drydock: values at failure ---
      result = CompletedProcess(args=['sh', 'sources/stage_contract.sh', 'decoder'], returncode=1, stdout='', stderr='')
    --- drydock: end values ---
    Traceback (most recent call last):
      File "e425f908-bdb4-573d-a0e6-0ed52d79c611.py", line 10, in <module>
        assert result.returncode == 0, result.returncode
               ^^^^^^^^^^^^^^^^^^^^^^
    AssertionError: 1

## Repair attempts
- attempt 0 (initial build): failed; 1/8 checks model=haiku; execution 20261121.013921.056Z-fac7b183; reason: governed acceptance failed: decoder-contract
- attempt 1 (repair 1): failed; 1/8 checks model=haiku; execution 20261121.014123.741Z-47134822; reason: governed acceptance failed: decoder-contract
- attempt 2 (repair 2): failed; 1/8 checks model=haiku; execution 20261121.014219.720Z-e955f003; stopped: deterministic acceptance score did not improve on 2 consecutive calls; reason: governed acceptance failed: decoder-contract

## Agent self-report (advisory)
The build agent declared a failure. This report is advisory; Drydock's execution and deterministic checks determine the block's outcome.
- summary: The seven decode-dependent checks need a parser that later stories provide, and `toml.Decode` is only a stub in this block.
- detail:
    The boundary code and its tests are correct and pass. The seven checks listed above fail with "parser not built". Writing the grammar here would implement later stories. Run the parser stories first, or confirm that this block should ship the stub. Rerunning this block alone cannot make those checks pass.

## Failure
- summary: governed acceptance failed: decoder-contract
- detail:
    decoder-contract: FAIL (exit 1) · sh sources/stage_contract.sh decoder

## Build summary
The feedback is the same as the last pass, and the candidate was restored to baseline again. I'll check the disk before reapplying.The disk is at the skeleton again and there is no `Decode` anywhere. I'm reapplying the same six files.The seven decoder acceptance checks (`dc-valid-exit`, `dc-empty-document`, `dc-table-nesting`, `dc-array-tags`, `dc-bool-tag`, `dc-empty-array`, `dc-stage-gate`) still fail, and this repair pass can't fix them. The `internal/toml.Decode` they need doesn't exist anywhere in the target, and I haven't written it. The grammar belongs to the parser stories (lexical boundaries, lexical scalars, strings, keys, tables, inline arrays, datetimes). `sources/toml-v1.0.0.md` is staged for those stories.

Building a parser here would implement future stories out of scope, so I kept `Decode` as a stub that always errors. That keeps the binary compiling and the contract boundary testable. These checks are not `AC_BROKEN`: they will pass once a real parser replaces the stub.

The candidate had been restored to the skeleton again, so I rewrote the same six files from the feedback diff. They are `main.go`, `run.go`, `run_test.go`, `decode.go`, `value.go` and `value_test.go`. Nothing else changed, so the result is identical to the previous pass.

**Checks run after reapplying:**
- `gofmt -l .` printed nothing and `go vet ./...` was clean.
- `CGO_ENABLED=1 go test -race -cover -count=1 ./...` passes in both packages (95.2% and 83.3% coverage).
- `sh sources/stage_contract.sh architecture` exits 0, so `arch-go-mod`, `arch-main-package` and `arch-gate` pass.
- `sh sources/stage_contract.sh decoder` exits 1, because the valid-input case hits the stub.
- `dc-invalid-exit` passes only because the stub rejects every input.

Repeating this block cannot change the outcome. To go forward, either run the parser stories first or confirm that the stub is acceptable for this block.

RESULT: FAILED

FILES CHANGED:
- cmd/toml-decoder/main.go
- cmd/toml-decoder/run.go
- cmd/toml-decoder/run_test.go
- internal/toml/decode.go
- internal/toml/value.go
- internal/toml/value_test.go

SUMMARY:
The process boundary is implemented and tested. It reads all of stdin before writing, encodes into a buffer, keeps stdout empty on every failure path, writes one diagnostic to stderr on failure, and exits 0 or 1. The architecture gate passes. The seven decode-dependent checks fail because `toml.Decode` is a stub until the parser stories provide the grammar.

BLOCKERS:
- No TOML parser exists in this block. `internal/toml.Decode` has to come from the parser stories before the seven decode-dependent checks can pass.

FAILURE_SUMMARY: The seven decode-dependent checks need a parser that later stories provide, and `toml.Decode` is only a stub in this block.
FAILURE_DETAIL: The boundary code and its tests are correct and pass. The seven checks listed above fail with "parser not built". Writing the grammar here would implement later stories. Run the parser stories first, or confirm that this block should ship the stub. Rerunning this block alone cannot make those checks pass.

## Diagnosis

CAUSE: The seven decode-dependent checks fail because `internal/toml.Decode` is an intentional stub in this block; the TOML grammar belongs to later parser stories, so no repair pass in this block can make them pass.
DO: Run the parser build stories first (lexical boundaries, lexical scalars, strings, keys, tables, inline arrays, datetimes) so `internal/toml.Decode` is implemented, then rerun `drydock build toml --step block-2`.
DO: If this block is meant to ship the stub, confirm that with the owner of the block plan so its acceptance criteria are scoped to the boundary checks only.
