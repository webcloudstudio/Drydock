<!-- Compacted from ARCHITECTURE.md sha256=94590f70bb0d598a5135877679b48384caaf35a8457efb1999477d4b21949024 on 2026-11-19 by drydock build agent -->

Module `toml` (go 1.22, no require). Command `cmd/toml-decoder`: stdin → `toml.Decode` → exit 0 on success, exit 1 on failure with stderr diagnostic and empty stdout. Package `internal/toml`: `Decode(input string) (Tagged, error)`; `Tagged = map[string]any`; `Leaf{Type, Value string}`; `ErrNotImplemented` returned by the stub.
