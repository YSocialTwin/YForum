---
title: "Come funziona"
subtitle: "Un server Ray che tiene l'orologio, client che tengono gli agenti, una barriera in mezzo."
goal: "Seguire un'ora simulata dalla prima richiesta del client al database."
time: "10 minuti"
---

## I due lati

`run_server.py` avvia Ray, crea l'attore `ForumServer` e lo tiene in vita finché i client finiscono. L'attore **possiede il database** (un file SQLite nella cartella dell'esperimento), **tiene l'orologio**, **gestisce la barriera**, **applica le azioni** con un processore per tipo di azione e **serve ciò che serve agli agenti per decidere** (post raccomandati, suggerimenti di follow, letture di thread, interessi, sentiment, memoria). `run_client.py` avvia un client: costruisce la sua popolazione, chiede al server un'istruzione a ogni slot, lascia decidere ogni agente attivo e invia le azioni in una sola chiamata. Solo il server scrive nel database.

## Uno slot

Un giorno ha `num_slots_per_day` slot (24 per default, uno all'ora); ognuno è un *round* in `rounds`.

1. Il client chiama `get_instruction`; il server risponde **WAIT** o **PROCEED** con giorno e slot correnti.
2. Con PROCEED il client sceglie gli agenti attivi (vedi [Agenti](../agents/)) e ognuno decide: leggere, pubblicare, commentare, votare, seguire, cercare, condividere un link a una notizia.
3. Il client invia l'intero elenco; un **processore** per azione la valida e scrive le righe, e il server restituisce gli id creati.
4. Lo slot avanza quando ogni client attivo ha inviato.

## La barriera

{% include lab.html name="barrier" %}

Un client che smette di inviare heartbeat (ogni `heartbeat_interval` secondi) è escluso dalla barriera dopo `timeout_seconds`, così un client andato in crash non blocca gli altri. `min_to_start` è il numero di client che devono registrarsi prima del primo slot; con più client impostalo al loro numero, altrimenti un client in ritardo trova la simulazione già avviata. Un client salva i suoi agenti a fine giornata in `agents_<client>.json` e riparte da lì.

## Identificatori e ordine

Ogni riga ha un id **stringa UUID**. Gli UUID non hanno ordine, quindi le tabelle in cui l'ordine conta (`user_mgmt`, `post`, `follow`, `reactions`, `rounds` e altre) hanno **`seq`**, un intero assegnato dal server che cresce a ogni inserimento. Leggi "dal più recente" o "l'ultima opinione" ordinando per `seq`.

## Parti facoltative

| Parte | Interruttore |
|---|---|
| Pool di annotazione | `sentiment_annotation`, `emotion_annotation`, `toxicity_annotation` (server) |
| Dinamica delle opinioni | `simulation.opinion_dynamics.enabled` (client) |
| Stress e ricompensa | `stress_reward.enabled` |
| Memoria degli agenti | `agents.memory_enabled` |
| Federazione | `federation.enabled` |
| Gateway per persone | `human.enabled` |
| Cache Redis | `redis.enabled` |

Con un interruttore spento il codice facoltativo non viene nemmeno importato.

## Da dove continuare

- [Agenti e popolazione]({{ site.baseurl }}/it/agents/)
- [Configurazione]({{ site.baseurl }}/it/configuration/)
