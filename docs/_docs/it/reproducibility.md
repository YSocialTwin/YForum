---
title: "Riproducibilità"
subtitle: "Lo stesso seme con un solo client dà lo stesso database; questa pagina dice che cosa lo rompe."
goal: "Sapere quando una run si può ripetere esattamente e quando solo in modo statistico."
time: "10 minuti"
---

## Da dove viene il seme

`seed` in `server_config.json` avvia il flusso degli identificatori: ogni id è un UUID derivato dal seme, da un'*epoca* e da un contatore, quindi una run riproduce gli stessi id e restano unici. `seed` in `client_config.json` semina ogni scelta casuale degli agenti; il generatore di una decisione è costruito dal seme del client, dal nome del client, dal giorno, dallo slot e dalla fase, così una decisione non dipende da quanti numeri casuali hanno estratto le altre. In una run ripresa l'epoca è il numero di round già salvati, quindi i nuovi id non possono scontrarsi con i vecchi.

{% include lab.html name="repro" %}

## Che cosa è coperto

Gli agenti a regole sempre; gli agenti a modello con `llm.backend: "stub"` (la sua risposta è funzione del prompt); e il pool di annotazione, le cui righe sono scritte nell'ordine di invio.

## Che cosa lo rompe

Un **modello reale** (il campionamento oltre temperatura zero cambia il testo e tutto ciò che ne dipende); **più client** (ognuno è deterministico, ma l'ordine in cui le loro azioni arrivano al server in uno slot non è fisso, quindi id e `seq` dipendono dai tempi; il contenuto è statisticamente equivalente); i **partecipanti umani**; la **federazione**; e qualunque cambio di configurazione, popolazione, feed o prompt.

## Controllare una run

`python scripts/f5_run.py run --out DIR --agents 100 --days 3 --clients 1 --seed 1` esegue un esperimento a regole e scrive in `DIR/result.json` un'impronta del contenuto del database; due run con lo stesso seme danno impronte uguali. Quando l'identità non è attesa, confronta le distribuzioni (conteggi per giorno e slot, commenti per thread, voti per post, follower per agente).

## Da dove continuare

- [Configurazione]({{ site.baseurl }}/it/configuration/)
- [Eseguire un esperimento]({{ site.baseurl }}/it/running/)
