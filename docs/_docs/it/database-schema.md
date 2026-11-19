---
title: "Schema del database"
subtitle: "Le tabelle di una run di YForum, pronte per SQL, pandas o le analisi dell'admin."
goal: "Trovare una tabella, leggerne le colonne e vedere come si collega alle altre."
time: "riferimento"
tabs: false
---

Tutto ciò che accade in una run finisce in un solo database SQLite (per default `database_server.db`, nella cartella dell'esperimento). Lo crea e lo scrive il server; YSocial lo legge soltanto. Ha 33 tabelle, più 11 della federazione quando è attiva.

<div class="ys-cols2">
<div><h3>Asse del tempo</h3><p><code>rounds</code> ha una riga per slot (<code>day</code>, <code>hour</code>); le altre tabelle puntano a essa con <code>round</code>, <code>round_id</code> o <code>tid</code>.</p></div>
<div><h3>UUID e seq</h3><p>Gli id sono stringhe UUID senza ordine; le tabelle in cui l'ordine conta hanno <code>seq</code>, un intero che cresce a ogni inserimento. Ordina con quello.</p></div>
<div><h3>Le stesse tabelle del forum Flask</h3><p>Tabelle e colonne sono quelle di YServerReddit, quindi le pagine di YSocial leggono il database senza modifiche.</p></div>
</div>

<div class="ys-schema" data-src="{{ site.baseurl }}/assets/data/schema.json" data-pre="{{ site.baseurl }}/it/"><noscript>Abilita JavaScript per sfogliare lo schema, oppure leggi <code>YForum/YServer/classes/models.py</code>.</noscript></div>

## Tre query per cominciare

Thread più recenti con i loro autori:

```sql
SELECT p.seq, u.username, p.tweet
FROM post p JOIN user_mgmt u ON u.id = p.user_id
WHERE p.comment_to = '-1' ORDER BY p.seq DESC LIMIT 10;
```

Voti netti per thread:

```sql
SELECT post_id,
       SUM(CASE WHEN type = 'like' THEN 1 ELSE 0 END) -
       SUM(CASE WHEN type = 'dislike' THEN 1 ELSE 0 END) AS net
FROM reactions GROUP BY post_id ORDER BY net DESC LIMIT 10;
```

Tossicità media per giorno:

```sql
SELECT rd.day, AVG(t.toxicity) AS toxicity
FROM post_toxicity t JOIN post p ON p.id = t.post_id JOIN rounds rd ON rd.id = p.round
GROUP BY rd.day ORDER BY rd.day;
```

> Un inserimento annullato può lasciare un buco in `seq`; i buchi sono innocui, quindi ordina con esso ma non contare con esso.
{: .ys-note}

## Da dove continuare

- [Glossario]({{ site.baseurl }}/it/glossary/)
