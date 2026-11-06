# YForum

<p align="center">
  <img src="docs/banner.png" alt="YForum: Forum runtime, a plugin for YSocial">
</p>

> Ray runtime for Reddit-style forum experiments: threads, comments, votes, follows and interchangeable content recommenders on HPC clusters.

<p align="center">
  <a href="https://github.com/YSocialTwin/YSocial"><b>YSocial</b></a> &nbsp;·&nbsp;
  <a href="https://y-not.social/plugins">Plugins</a> &nbsp;·&nbsp;
  <a href="#documentation">Documentation</a> &nbsp;·&nbsp;
  <a href="https://y-not.social/">Website</a>
</p>

<p align="center">
  <a href="https://www.gnu.org/licenses/gpl-3.0"><img src="https://img.shields.io/badge/License-GPL%20v3-blue.svg" alt="License: GPL v3"></a>
</p>

**Contents:** [Overview](#overview) · [Features](#features) · [Requirements](#requirements) · [Installation](#installation) · [Usage](#usage) · [Configuration](#configuration) · [Documentation](#documentation) · [Testing](#testing) · [Contributing](#contributing) · [Citation](#citation) · [License](#license)

## Overview

YForum is a Ray-based simulator of a Reddit-style forum for the YSocial ecosystem. It is the HPC counterpart of the Flask pair YServerReddit + YClientReddit and follows the runtime architecture of YSimulator: one orchestrator actor owns the database and the clock, one or more clients run the agents. The goal is that an experiment run with YForum gives the same results, up to statistical equivalence, as the Flask stack, at the scale a cluster allows. In YSocial it is installed from the *Plugins* page of the admin panel (group *HPC*, see [`docs/installation.md`](docs/installation.md)); it also runs on its own, without YWeb.

> **Status: release candidate under review.** Phases F0-F12 are implemented and the YSocial integration (F12) is done; the equivalence and performance campaign (F13) and the gates that need a person are listed in [`docs/phases.md`](docs/phases.md) and [`docs/decisions.md`](docs/decisions.md).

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

A run is configured by `server_config.json` and `client_config.json` in the experiment folder, validated by the JSON Schemas `schemas/config/server_config.schema.json` and `client_config.schema.json`. Unknown keys and out-of-range values stop the start-up with the path of the key. To check a folder without starting Ray:

```bash
python -m YForum.cli.validate --config example/empty_cycle
```

## Environment for the gates and the pilot

```bash
python -m venv ~/.venvs/yforum && . ~/.venvs/yforum/bin/activate   # Python >= 3.10 (or a conda env)
pip install -r requirements-dev.txt -r requirements-reference.txt  # the second file: what the reference side needs
PYTHON=$(which python) scripts/run_gate_tests.sh G6                # a preflight checks the environment first
pip install -r requirements-annotation.txt                          # optional: detoxify/torch, needed for a passing G7
pip install -r requirements-memory.txt ollama                       # optional: the memory engine and the embedding client (G9)
ollama pull embeddinggemma                                          # the embedding model of the agent memory (G9)
```

### Agent memory (F9)

Language-model agents have, as in the reference, a run-scoped memory (events, social and thread cards, a community digest,
reflections and summaries) served by the `/memory/*` routes of the server (`MemoryService`), a decision log
(`/log/agent_decision`) and the proactive affect. All three are **on by default**, as in the reference agent; turn them off
with `agents.memory_enabled`, `agents.decision_logging_enabled` and `agents.proactive_affect_enabled` (`false`). The memory
engine of the prompts is the package `yclient-memory` (`requirements-memory.txt`), a declared dependency that is used and
not copied; without it the agent falls back to the reference's legacy helpers. Embeddings come from Ollama
(`embeddinggemma`, section `memory_embeddings` of the server configuration, background indexing with the states
`pending`, `ready`, `failed`); without a reachable model retrieval is lexical. Memory writes are collected as actions of the
batch (`MEMORY_WRITE`, `DECISION_LOG`), reads go through the server link (see `docs/parity/deviations.md`, DV-12 to DV-14).
`scripts/memory_scenario.py` runs the scripted scenario of gate G9 (`--reference` compares it with the reference server).

### News and images (F10)

The forum reads external content as the reference does. The client loads RSS/Atom/Reddit feeds (`rss_feeds.json`, or a URL
list) and the image feeds into its own content store (`YForum/YClient/news_feeds`, same files `rss_feeds.json` and
`feed_small.json`); the agents choose news and links (`select_news`, `select_link`) and images (`select_image`, annotated by
the vision model `llm_v` with a check that the caption does not copy the description). The writes (`NEWS`, `IMAGE_POST`,
`COMMENT_IMAGE`, `SHARE`) are actions of the batch; the routes `/news`, `/get_article`, `/get_article_by_title`, `/share`,
`/image_post`, `/get_image_post` and `/comment_image` are served by `NewsService` and `ImageService`. Configuration: the
`news` section of the client (`feeds_file`, `urls_file`, `max_urls`, `image_feeds`, `pages`) and `share_enabled` on the server
(`/share` stays off without federation). Rollback per service: the server modules `news`, `image`, `image_post`. CI uses
recorded feeds (`tests/fixtures/feeds`), never the network. See `docs/parity/deviations.md`, DV-15 to DV-17.

## Federation and human participants (F11)

Federation is off by default: with it off YForum is a single forum (no calls, no random draws). It needs the optional SDK
`ysocial_federation` (repository YFederation); without it the runtime works and the federation tests are skipped. Server side:
`server.federation.enabled` builds the adapter and the SafeGate, adds the `/federation/*` methods, the cross-post with the
platform and name of the destinations, the quotation with a structured reference to the original author, the topic migration
and the "shared from" link (and opens `/share`). Client side: the `federation` section of the client configuration.

People take part through the human gateway (`server.human.enabled`, off by default): `run_gateway.py` (HTTP on loopback with a
token) and `run_offline_gateway.py` (server stopped, same rules). A person acts with the same processors as an agent and can set
only the fields listed in [`docs/human-gateway.md`](docs/human-gateway.md); the identity is `human:<YWeb user id>`. The security
review is [`docs/gates/G11-security-review.md`](docs/gates/G11-security-review.md). See `docs/parity/deviations.md`, DV-18 to DV-21. The gate of the phase, a gate for a person, is `scripts/run_gate_tests.sh G11` and its report [`docs/gates/G11-report.md`](docs/gates/G11-report.md); the two-platform World Simulation run is `scripts/federation_world_run.py`.

## Documentation

- [`docs/installation.md`](docs/installation.md): installation from YSocial and standalone, what the bundle contains and what it does not
- [`docs/phases.md`](docs/phases.md): implementation phases F0-F13 and their gates
- [`docs/provenance.md`](docs/provenance.md): files copied from YSimulator and YDating, with source commit and hash
- [`docs/pilot.md`](docs/pilot.md): pilot of phase F6 (100 agents x 3 days) and protocol of the blind reading
- [`docs/human-gateway.md`](docs/human-gateway.md): human gateway, actions, allowed fields and limits (F11)
- [`docs/decisions.md`](docs/decisions.md): open questions and deviations, with options and recommendation
- [`docs/gates/G1-report.md`](docs/gates/G1-report.md): report of the gate of phase F1 (generated by `scripts/run_gate_tests.sh G1`)
- [`docs/gates/G2-report.md`](docs/gates/G2-report.md): evidence for the gate of phase F2, a gate for a person (generated by `scripts/run_gate_tests.sh G2`)

## Testing

```bash
pip install -r requirements-dev.txt
python -m pytest -q                  # unit and integration tests, no cluster
python -m pytest -q -m ray           # tests that start a local Ray cluster
scripts/run_gate_tests.sh G1         # the checks of a phase gate (G1 or G2)
python scripts/parity_status.py      # routes of the reference covered, by phase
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
