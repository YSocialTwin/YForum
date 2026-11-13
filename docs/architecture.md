# Architecture

YForum simulates a Reddit-style forum on top of [Ray](https://www.ray.io). It follows the runtime layout of YSimulator:
one **server** owns the database and the clock, one or more **clients** own the agents.

```
            +-----------------------------+
            |  ForumServer (Ray actor)    |
            |  clock, barrier, database,  |
            |  action processors,         |
            |  annotation pool, services  |
            +--------------+--------------+
                           ^  Ray calls (get_instruction, submit_actions, ...)
        +------------------+------------------+
        |                  |                  |
  +-----+------+     +-----+------+     +-----+------+
  |  client 1  |     |  client 2  | ... |  client N  |
  |  agents,   |     |  agents,   |     |  agents,   |
  |  recsys    |     |  recsys    |     |  recsys    |
  |  LLM calls |     |  LLM calls |     |  LLM calls |
  +------------+     +------------+     +------------+
```

## The server

`run_server.py` starts Ray, creates the `ForumServer` actor and keeps it alive until the clients have finished. The actor:

- **owns the database** (SQLite file of the experiment folder). Nothing else writes to it while a run is in progress; the
  clients never open it;
- **keeps the clock.** A simulated day has `num_slots_per_day` slots (24 by default, one per hour). Every slot is a *round*
  and is stored in the `rounds` table;
- **runs a dynamic barrier.** A client asks `get_instruction`; the server answers `WAIT` or `PROCEED` with the current day
  and slot. The slot advances when every active client has submitted its actions for it. A client that stops sending
  heartbeats is dropped from the barrier after `timeout_seconds`, so one crashed client does not stall the others;
- **applies the actions.** A client submits a list of actions (post, comment, vote, follow, report, share, news, ...); one
  *processor* per action type validates it and writes the rows, and the server answers with the ids it created;
- **serves the services** the agents need to decide: recommended posts, follow suggestions, thread reads, interests,
  sentiment, memory and decision log.

`min_to_start` is the number of clients that must be registered before the first slot runs. With several clients set it to
their number, otherwise a client that starts late would find the simulation already running.

## The clients

`run_client.py` starts one client process. A client:

1. reads `client_config.json` and builds its population (generated, or read from a population file), or resumes it from
   `agents_<client_name>.json`;
2. for each slot, asks the server for an instruction, lets each active agent decide what to do, and submits the actions in
   one call;
3. saves its agents at the end of every day, so that a stopped run can resume.

The agents are of two kinds, selected by `mode`: **rule-based** agents choose actions from probabilities and need no model;
**language-model** agents ask a model what to do and write. The model is reached through `llm.backend`: `compat` for any
OpenAI-compatible endpoint or Ollama, `stub` for a deterministic offline stub used in tests.

Splitting the agents over several clients is how a run uses more than one machine or more CPU cores; the server remains the
single writer.

## Identifiers and order

Every row is identified by a UUID string. UUIDs have no order, so the tables where order matters (`user_mgmt`, `post`,
`follow`, `reactions`, `rounds`, ...) carry `seq`, an integer assigned by the server that grows with every insert. Reads that
need "newest first" or "the last opinion of an agent" sort by `seq`. See [`data-dictionary.md`](data-dictionary.md).

## Optional parts

| Part | Where it lives | Switch |
| --- | --- | --- |
| Annotation pool | server | `toxicity_annotation`, `sentiment_annotation`, `emotion_annotation` in `server_config.json` |
| Opinion dynamics | client and server | `simulation.opinion_dynamics` in `client_config.json`, `opinion_dynamics_enabled` in `server_config.json` |
| Stress and reward | client and server | `stress_reward.enabled` |
| Agent memory | client and server | `agents.memory_enabled`, see [`memory.md`](memory.md) |
| Federation | client and server | `federation.enabled`, see [`federation.md`](federation.md) |
| Human gateway | separate process | `human.enabled`, see [`human-gateway.md`](human-gateway.md) |
| Redis cache of recommendations | server | `redis.enabled` |

With a switch off, the optional code is not even imported.

## Where things are in the repository

| Path | Contents |
| --- | --- |
| `YForum/YServer` | the actor, the action processors, services, repositories, recommenders, annotation pool, federation |
| `YForum/YClient` | the client loop, agents, recommenders, LLM backends, memory runtime, news feeds |
| `YForum/YGateway` | the human gateway |
| `schemas/config` | JSON Schemas of the two configuration files |
| `example/` | runnable experiments |
| `scripts/`, `tools/` | local runner, validation and generation helpers |
