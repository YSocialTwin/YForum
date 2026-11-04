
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
