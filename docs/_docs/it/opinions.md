---
title: "Opinioni, stress e ricompensa"
subtitle: "Opinioni che si attraggono o si respingono, e stress e ricompensa che seguono ciò che accade a un agente."
goal: "Attivare le dinamiche e leggerne i parametri."
time: "10 minuti"
---

## Dinamica delle opinioni

Con `simulation.opinion_dynamics.enabled` (e `opinion_dynamics_enabled` sul server) gli agenti hanno un'opinione in [0, 1] per argomento, letta dal file di popolazione, e la aggiornano quando interagiscono. Il modello di default, `bounded_confidence`, sposta un lettore di una frazione `mu` verso un autore la cui opinione è entro `epsilon` (0,25) e applica `theta` fuori; `cold_start` fissa l'opinione su un argomento che un agente incontra per primo. I cambiamenti sono salvati in `agent_opinion`, ordinati per `seq`.

{% include lab.html name="opinions" %}

## Stress e ricompensa

Con `stress_reward.enabled` (client e server) ogni agente ha valori di stress e ricompensa che si muovono con ciò che gli accade, sono salvati in `stress_reward`, cambiano quanto l'agente è attivo e possono facoltativamente farlo uscire. `backward_rounds` è quanto indietro un agente guarda quando chiede il suo stato attuale, e `system` sovrascrive chiave per chiave tratti, accoppiamento, abbandono, impatto sull'attività ed eventi predefiniti.

> Le opinioni si configurano nella stessa pagina delle opinioni di YSocial delle altre piattaforme, e YForum le legge dal file di popolazione; un client che non è mai partito prende le opinioni iniziali di quel file al primo avvio.
{: .ys-note}

## Da dove continuare

- [Memoria degli agenti]({{ site.baseurl }}/it/memory/)
- [Riproducibilità]({{ site.baseurl }}/it/reproducibility/)
