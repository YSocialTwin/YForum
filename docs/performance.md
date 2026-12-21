# Performance

What makes a run slow, and what to change. The figures come from one test machine with **4 CPUs**, with server, clients and
Ray on the same CPUs, so read them as orders of magnitude and measure on your own hardware.

## Measured

100 agents, 3 days, one client, rounds per second (mean over 20 seeds), YForum against the Flask pair on the same machine:

| Scenario | Flask reference | YForum | Ratio |
| --- | --- | --- | --- |
| rule-based | 4.2 | 21.2 | 5.1 |
| stub model | 2.1 | 6.3 | 3.0 |

1,000 agents, 3 days, rule-based, by number of clients:

| Clients | Rounds per second | Relative to 1 client |
| --- | --- | --- |
| 1 | 2.5 | 1.00 |
| 2 | 2.8 | 1.12 |
| 4 | 2.9 | 1.15 |
| 8 | 2.8 | 1.10 |

On this machine more clients help little. Clients, server and Ray compete for the same four CPUs, and the server is the only
writer. On a machine with more cores a previous measurement (1,000 agents, 7 days, a different machine) gave 1.38 times with
four clients. Not yet measured: 10,000 agents, more than eight clients, a GPU-served local model.

## With a language model, the model is the cost

A run with language-model agents spends nearly all its time waiting for the model: every action choice, comment, post and
yes/no is a call. What helps:

- a model server that batches requests (vLLM, llama.cpp server) rather than one request at a time;
- fewer calls per action: `agents.thread_browse_mode: "off"` removes the reading of threads, `simulation.emotion_annotation:
  false` removes the second call that labels the emotions of each text, `agents.memory_enabled: false` removes memory
  summaries and reflections;
- a smaller `servers.llm_max_tokens`, and the reply limits `comment_max_chars` and `post_max_chars`;
- several clients, so that the calls of different agents overlap.

## With the rule-based agents, the server is the cost

- put the experiment folder on a local disk: SQLite on a network disk is slow;
- use several clients only when the clients, not the server, are the bottleneck. Watch the CPU of the server process: if it is
  saturated, more clients will not help;
- keep `toxicity_annotation` off unless you need it, or raise `annotation_workers` (the model is loaded once per process);
- Redis can cache recommendations (`redis.enabled`), useful with many agents reading the same feed.

## Slots and agents

The work of a run grows with `starting_agents`, `num_days` and `num_slots_per_day`. Fewer slots per day (for example 12) halve
the number of barriers and rounds; keep server and clients on the same value.

## Ray on a cluster

Set `address` in `server_config.json` and `ray_address` in `client_config.json` to the head node, and give each experiment
its own `namespace`. With several machines set `YSOCIAL_RAY_MODE=cluster`, `RAY_AUTH_MODE=token` and the same token before starting any process (README, "Running across machines").
