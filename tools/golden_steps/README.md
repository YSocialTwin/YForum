# Golden steps

Each `s<NN>_<name>.py` defines `STEPS`, a list of dicts executed in order by `tools/record_golden.py`:

| Key | Meaning |
|---|---|
| `name` | unique, human-readable label |
| `method` | HTTP method (default POST) |
| `path` | route path |
| `json` | request body (sent as JSON text; omit for none) |
| `query` | query-string dict |
| `kind` | `normal` or `edge` (invalid payload, missing entity, boundary value) |

Rules: every group runs in its own fresh database after `s00_seed` (a `late` key holding a callable may resolve ids at send time); a group may rely only on the seed state
(see the docstring of `s00_seed.py`), never on another group. Destructive routes (`/reset`,
`/change_db`, `/shutdown`) belong to the last group. Every one of the 73 routes in
`tests/parity/routes.csv` needs at least one `normal` and one `edge` step (or a documented
reason in `tests/parity/golden-exclusions.md`).
