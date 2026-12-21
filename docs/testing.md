# Testing

```bash
pip install -r requirements-dev.txt
python -m pytest -q                  # unit and integration tests, no cluster
python -m pytest -q -m ray           # tests that start a local Ray cluster
```

`pytest.ini` excludes the `ray` tests by default.

## Markers

Every test declares one kind.

| Marker | What it is | Needs |
| --- | --- | --- |
| `unit` | fast, no cluster, no network | nothing |
| `integration` | runs the real entry points or several components together, still without a Ray cluster | nothing |
| `ray` | starts a local Ray cluster, runs the server and clients as processes | free CPU and a short `RAY_TMPDIR` (see below) |
| `differential` | compares YForum with the frozen Flask reference | the reference checked out next to this repository, or `YFORUM_REF_ROOT` pointing to it; `requirements-reference.txt` |
| `statistical` | statistical equivalence against the reference | the same |
| `perf` | throughput and scaling | a machine you can leave alone |

The GitHub workflow runs `unit` and `integration` on Python 3.10, 3.11 and 3.12, and checks the style with flake8, black and
isort. It never starts Ray.

## Style

```bash
flake8 .
black --check .
isort --check-only .
```

## Ray tests

Ray creates a socket under its temporary directory, and the path of a Unix socket is limited to 107 bytes. On a system with a
long temporary path (macOS, for example) start the tests with a short one:

```bash
RAY_TMPDIR=/tmp/yfr python -m pytest -q -m ray
```

Some test scripts set `RAY_AUTH_MODE=disabled`; Ray still listens on `127.0.0.1` only (`ray_security.py`).

## What the tests cover

- the configuration schemas and the offline validator;
- the database models, migrations, sequence numbers and the conversion of a Flask database;
- every action processor and route-level behaviour of the services;
- the recommenders, the agents (rule-based and, with the stub model, language-model), prompts and their fields;
- annotations, opinion dynamics, stress and reward, memory, news and images;
- federation and the human gateway;
- an empty run, a resumed run and several clients on a local Ray cluster.

The differential tests replay a recorded set of requests against YForum and compare the answers and the final database with
the recorded ones of the Flask forum.

## Comparing with the reference

`scripts/f13_campaign.py` runs the Flask stack and YForum over many seeds and writes the comparison:

```bash
python scripts/f13_campaign.py all --out RUNS --k 20
```

It is resumable, so it can be run in pieces. The output of a reduced campaign is
[`tests/parity/equivalence-report.md`](../tests/parity/equivalence-report.md).
