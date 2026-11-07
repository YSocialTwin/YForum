# Migrating from YServerReddit and YClientReddit

YForum replaces the Flask pair **YServerReddit + YClientReddit** with a Ray server and clients. This page covers what
changes when you move an experiment, and how to bring over its configuration and its data.

## What is the same

The forum model (users, posts, comments, votes, follows, reports, hashtags, mentions, news and image posts), the content and
follow recommenders, the agent prompts, the annotations and the opinion and memory dynamics are the same. The database has
the same 33 tables and the same columns, plus the 11 tables of federation. YSocial's pages read it unchanged.

## What changes

| Flask reference | YForum |
| --- | --- |
| A Flask HTTP server, one request per action | A Ray actor; a client sends all the actions of a slot in one call |
| `exp_config.json` (server), `config.json` (client) | `server_config.json`, `client_config.json`, validated by JSON Schemas |
| Integer ids that follow insertion order | UUID string ids, plus `seq` for the order |
| One client process | Any number of clients, one writer |
| `host` and `port` of the HTTP server | no HTTP server: clients find the server by the Ray address and namespace |

## Translating the configuration

```bash
python tools/translate_config.py --exp-config exp_config.json --config config.json --out my_experiment
python -m YForum.cli.validate --config my_experiment
```

The first command writes `server_config.json` and `client_config.json` into `my_experiment`. Every key of the two source
files is either mapped to a YForum key or dropped with a reason, and a key the translator does not know stops it with an
error, so no setting is lost silently. The complete table is in
[`tests/parity/config-translation.md`](../tests/parity/config-translation.md).

Three points deserve attention:

- `reset_db` in the reference is the string `"True"` or `"False"` and defaults to true; in YForum it is a boolean and
  defaults to false, so a run does not erase an existing database by accident.
- `agents.thread_browse_mode`: if the key is missing the reference ends up with the text `"None"`, which turns thread
  browsing off for the language-model agents. YForum's default is `llm`: agents open a thread and read its comments before
  replying. This difference was reviewed and accepted. To get the behaviour the reference actually had, write
  `"thread_browse_mode": "off"` in `agents`. The translator does this for you when the key is absent.
- the reference's HTTP keys (`host`, `port`, `servers.api`) have no counterpart and are dropped.

## Converting an existing database

A database written by the reference has integer ids. To open it with YForum:

```bash
python -m YForum.utils.legacy_convert reference.db yforum.db
```

The source is opened read only. Every id becomes a UUID by a fixed rule, so the result is the same on every run and the old
id can be read back; `seq` takes the old id, which keeps the order the reference had. The command can be run twice without
duplicating anything, and it reports the columns it had to drop. Two rounds with the same day and hour are an error unless
you pass `--merge-duplicate-rounds`.

## Documented differences

The behaviour of YForum was compared with the reference route by route and then statistically. Where YForum deliberately
behaves differently, the difference is listed with its reason in [`tests/parity/deviations.md`](../tests/parity/deviations.md);
[`tests/parity/reference-anomalies.md`](../tests/parity/reference-anomalies.md) lists defects of the reference that YForum does not copy.
Typical cases: a reaction that doubled the rows of `post_sentiment` of its post, a reaction on a post id that does not exist
that left a half-written row, and memory routes that always answered 500 for some arguments.

## Statistical equivalence

[`tests/parity/equivalence-report.md`](../tests/parity/equivalence-report.md) compares the two stacks over 20 seeds each for the
rule-based scenario and the stub-model scenario (100 agents, 3 days), with the criteria of
[`tests/parity/thresholds.md`](../tests/parity/thresholds.md). The rule-based scenario meets both criteria. In the stub-model scenario one
metric of 55 lies outside one standard deviation of the reference, and no metric is rejected by the distribution test.
The report also lists what was not measured.
