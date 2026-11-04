
## Q-3 — Schema pulito del server senza colonne di `websites` (F0)

`data_schema/database_clean_server.db` non contiene `websites.fetch_images_from_url` e
`fetch_images_timeout` presenti in `modals.py`: `/news` risponde 500 sul database pulito.
Le migrazioni additive (`schema_migrations.py`) forse le aggiungono all'avvio vero del server,
ma il bootstrap di test non le esegue.
Raccomandazione: in F0/G0 rigenerare i golden di `/news` dopo aver applicato le migrazioni
del riferimento (come fa `y_server_run.py`); in alternativa accettare che F10 parta dal modello
dati di `modals.py` e non dal file `.db`.

## Q-4 — Compatibilità "bug per bug" con il riferimento (F0)

Il riferimento ha anomalie (elenco in `parity/reference-anomalies.md`).
Opzioni: A) replicare il comportamento osservabile per input validi e la classe di stato per
input non validi; B) correggere i difetti evidenti e registrare ogni deviazione.
Raccomandazione: A come regola generale, B solo per i pochi casi in cui il riferimento è
palesemente rotto (`/memory/get_context` con `other_user_id`), con deviazione dichiarata a G3/G6.

## Q-5 — Crescita esponenziale di `POST /reaction` nel riferimento (F0)

Ogni reazione raddoppia le righe di `post_sentiment` del post (13 reazioni = 8192 righe, 93 s per richiesta):
i 3 giorni × 100 agenti del riferimento non sono eseguibili senza una correzione.
La baseline di F0 è stata misurata su una copia privata del server con il solo filtro `is_reaction=0`.
Raccomandazione: YForum non replica la crescita (sarebbe un difetto, non una dinamica); l'equivalenza
si valuta rispetto al riferimento corretto in questo punto. Serve la tua conferma a G0.

## D-8 — Deviazione dal testo di F1: gruppo del plugin (F1)

Il testo di F1 dice `meta/info.json` "gruppo Forum". La decisione D-8 approvata dalla persona è gruppo
**HPC** (come YDating, YInstantMessaging e YPhotoSharing; stesso gruppo di `YSimulator/meta/info.json`).
Si segue D-8: `meta/info.json` ha `"group": "HPC"`, versione `0.1.0`, Python >= 3.10. Nessuna azione richiesta.

