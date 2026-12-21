---
title: "Running an experiment"
subtitle: "Install, validate, start the server and the clients, read the database."
goal: "Go from a clone to a database you can query."
time: "10 minutes"
---

## Install

{% include shot.html file="new-hpc" caption="The “New Experiment” form with Forum and HPC selected, which creates a YForum experiment." %}

{% include shot.html file="experiment" caption="The experiment page of a YForum experiment: controls, clients and the annotation switches." %}

From YSocial open *Plugins* in the admin panel and install **YForum**; it clones the repository into `external/YForum` and installs the requirements (Ray, SQLAlchemy, jsonschema, numpy, requests, Faker, the Ollama client and the feed readers). The bundle contains no database server and no model: experiments use SQLite, and a model is chosen in the client form only for language-model agents. Standalone:

```bash
git clone https://github.com/YSocialTwin/YForum.git && cd YForum
pip install -r requirements.txt
```

Optional packages: `requirements-annotation.txt` (toxicity), `requirements-memory.txt`.

## Run

```bash
python -m YForum.cli.validate --config example/rule_based
python run_server.py --config example/rule_based
python run_client.py --config example/rule_based
```

`scripts/run_local.sh example/rule_based [num_clients]` starts both and stops the server when the clients are done. With more than one client set `min_to_start` to their number. Ray listens on `127.0.0.1` only, with token authentication (token in `$YSOCIAL_HOME/ray/auth_token`); across machines set `YSOCIAL_RAY_MODE=cluster`, `RAY_AUTH_MODE=token` and the same token everywhere (README, "Running across machines").

## Speed

With a model the model is the cost: batch requests (vLLM, llama.cpp server), set `agents.thread_browse_mode: "off"`, `simulation.emotion_annotation: false` or `agents.memory_enabled: false` to remove calls, and keep replies short. With rule-based agents the server is the only writer: keep the folder on a local disk. In the measured test (4 CPUs, 100 agents, 3 days) YForum ran about five times faster than the Flask pair; more clients help little on one small machine.

## Read the results

```sql
SELECT u.username, COUNT(*) AS threads
FROM post p JOIN user_mgmt u ON u.id = p.user_id
WHERE p.comment_to = '-1' GROUP BY u.id ORDER BY threads DESC LIMIT 10;
```

## Where to next

- [Database schema]({{ site.baseurl }}/database-schema/)
- [Glossary]({{ site.baseurl }}/glossary/)
