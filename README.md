# YForum

> Ray runtime for Reddit-style forum experiments: threads, comments, votes, follows and interchangeable content recommenders on HPC clusters.

**Contents:** [Overview](#overview) · [Features](#features) · [Requirements](#requirements) · [Installation](#installation) · [Usage](#usage) · [Configuration](#configuration) · [Documentation](#documentation) · [Testing](#testing) · [Contributing](#contributing) · [Citation](#citation) · [License](#license)

## Overview

YForum is a Ray-based simulator of a Reddit-style forum for the YSocial ecosystem. It is the HPC counterpart of the Flask pair YServerReddit + YClientReddit and follows the runtime architecture of YSimulator: one orchestrator actor owns the database and the clock, one or more clients run the agents. The goal is that an experiment run with YForum gives the same results, up to statistical equivalence, as the Flask stack, at the scale a cluster allows. In YSocial it will be installed from the *Plugins* page of the admin panel; it also runs on its own, without YWeb.

> **Status: phase F1 (repository skeleton and empty cycle).** The runtime advances the simulation clock with a barrier and heartbeats but no agents act yet. The forum domain arrives phase by phase, see [`docs/phases.md`](docs/phases.md).

## Features

- **Orchestrator and clients over Ray.** A server actor with a dynamic barrier, client heartbeats and stale-client detection; any number of client processes.
- **Validated configuration.** `server_config.json` and `client_config.json` are checked against JSON Schemas, offline, with `python -m YForum.cli.validate`.
- **Standalone.** No dependency on YSocial, YSimulator or the Flask servers at run time.
- **Deterministic identifiers.** Rows are identified by UUID strings derived from the experiment seed.

## Requirements

- Python >= 3.10
- Ray >= 2.0, < 3.0

## Installation

```bash
git clone https://github.com/YSocialTwin/YForum.git
cd YForum
pip install -r requirements.txt      # or: pip install -e .
```

## Usage

```bash
python run_server.py --config example/empty_cycle     # starts Ray and the orchestrator actor
python run_client.py --config example/empty_cycle     # runs one client
```

`scripts/run_local.sh example/empty_cycle [num_clients]` starts both and stops the server when the clients are done. With more than one client set `min_to_start` in `server_config.json` to the number of clients, so that nobody joins late.

Local runs set `RAY_AUTH_MODE=disabled` unless it is already set; to run the cluster across machines export `RAY_AUTH_MODE=token` and `RAY_AUTH_TOKEN` before starting the server and the clients.

## Configuration

A run is configured by `server_config.json` and `client_config.json` in the experiment folder, validated by the JSON Schemas in `schemas/config/`. Unknown keys and out-of-range values stop the start-up with the path of the key. To check a folder without starting Ray:

```bash
python -m YForum.cli.validate --config example/empty_cycle
```

## Documentation

- [`docs/phases.md`](docs/phases.md): implementation phases F0-F13 and their gates
- [`docs/provenance.md`](docs/provenance.md): files copied from YSimulator and YDating, with source commit and hash
- [`docs/decisions.md`](docs/decisions.md): open questions and deviations, with options and recommendation

## Testing

```bash
pip install -r requirements-dev.txt
python -m pytest -q                  # unit and integration tests, no cluster
python -m pytest -q -m ray           # tests that start a local Ray cluster
scripts/run_gate_tests.sh G1         # the checks of a phase gate
```

Markers: `unit`, `integration`, `ray`, `differential`, `statistical`, `perf`. The GitHub CI runs only `unit` and `integration`.

## Contributing

Work happens on the branch `yforum/dev` with small commits named `[YF-F<phase>.<n>] YForum: <what changes>`; see [`docs/phases.md`](docs/phases.md).

## Citation

```bibtex
@article{rossetti2026ysocial,
  title={YSocial: An artificial intelligence powered social media virtual twin},
  author={Rossetti, Giulio and Stella, Massimo and Cazabet, R{\'e}my and Abramski, Katherine and Citraro, Salvatore and Cau, Erica and Failla, Andrea and Morini, Virginia and Pansanella, Valentina},
  journal={Big Data \& Society},
  volume={13},
  number={3},
  pages={20539517261431576},
  year={2026},
  publisher={SAGE Publications Sage UK: London, England}
}
```

## License

Released under the GNU General Public License v3.0. See LICENSE for details.
