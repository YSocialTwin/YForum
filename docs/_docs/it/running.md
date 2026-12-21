---
title: "Eseguire un esperimento"
subtitle: "Installa, valida, avvia il server e i client, leggi il database."
goal: "Andare da un clone a un database che puoi interrogare."
time: "10 minuti"
---

## Installa

{% include shot.html file="new-hpc" caption="Il modulo “New Experiment” con Forum e HPC selezionati, che crea un esperimento YForum." %}

{% include shot.html file="experiment" caption="La pagina di un esperimento YForum: controlli, client e interruttori delle annotazioni." %}

Da YSocial apri *Plugins* nel pannello admin e installa **YForum**; clona il repository in `external/YForum` e installa i requisiti (Ray, SQLAlchemy, jsonschema, numpy, requests, Faker, il client Ollama e i lettori di feed). Il pacchetto non contiene né un server di database né un modello: gli esperimenti usano SQLite, e un modello si sceglie nel modulo del client solo per gli agenti a modello. In autonomia:

```bash
git clone https://github.com/YSocialTwin/YForum.git && cd YForum
pip install -r requirements.txt
```

Pacchetti facoltativi: `requirements-annotation.txt` (tossicità), `requirements-memory.txt`.

## Esegui

```bash
python -m YForum.cli.validate --config example/rule_based
python run_server.py --config example/rule_based
python run_client.py --config example/rule_based
```

`scripts/run_local.sh example/rule_based [num_clients]` avvia entrambi e ferma il server quando i client hanno finito. Con più di un client imposta `min_to_start` al loro numero. Ray ascolta solo su `127.0.0.1`, con autenticazione a token (token in `$YSOCIAL_HOME/ray/auth_token`); tra macchine imposta `YSOCIAL_RAY_MODE=cluster`, `RAY_AUTH_MODE=token` e lo stesso token ovunque (README, "Running across machines").

## Velocità

Con un modello il costo è il modello: raggruppa le richieste (vLLM, server llama.cpp), imposta `agents.thread_browse_mode: "off"`, `simulation.emotion_annotation: false` o `agents.memory_enabled: false` per togliere chiamate, e tieni brevi le risposte. Con agenti a regole il server è l'unico a scrivere: tieni la cartella su un disco locale. Nel test misurato (4 CPU, 100 agenti, 3 giorni) YForum è stato circa cinque volte più veloce della coppia Flask; più client aiutano poco su una macchina piccola.

## Leggi i risultati

```sql
SELECT u.username, COUNT(*) AS threads
FROM post p JOIN user_mgmt u ON u.id = p.user_id
WHERE p.comment_to = '-1' GROUP BY u.id ORDER BY threads DESC LIMIT 10;
```

## Da dove continuare

- [Schema del database]({{ site.baseurl }}/it/database-schema/)
- [Glossario]({{ site.baseurl }}/it/glossary/)
