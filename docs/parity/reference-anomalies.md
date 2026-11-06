# Anomalie osservate nel riferimento durante la registrazione dei golden

Raccolte dagli scenari di F0 (commit congelati in `reference.md`). Ogni voce richiede una
decisione: **replicare** (YForum si comporta come il riferimento) o **correggere** (deviazione
registrata). Il default proposto è replicare il comportamento osservabile per input validi e
la classe di stato (2xx/4xx/5xx) per input non validi; vedi Q-4 in `../decisions.md`.

## Comportamento con input validi

- `/followers`: il campo `username` è sempre il nome dell'utente richiesto, non del follower.
- `/follow`: "A segue B" è salvato come `Follow(user_id=A, follower_id=B)`, cioè invertito rispetto ai nomi delle rotte.
- `/get_users_opinions`: restituisce anche le opinioni di utenti non più seguiti (filtra solo su `action="follow"`).
- `common_user_interests` per un utente senza interessi restituisce `[1, 2, 1, 2]` (da verificare).
- `/memory/get_context` con `other_user_id`: chiama `.all()` su un `select()` e risponde sempre 500; carta sociale ed eventi di coppia sono irraggiungibili (YForum: corretto per impostazione predefinita, DV-13; il flag `memory_reference_get_context_500` lo riproduce).
- `/reset` non svuota tutte le tabelle (per esempio `agent_custom_features`).
- `/change_db` risponde 200 ma la sessione continua a leggere il vecchio database.
- `/news`, `/get_article*`: lo schema pulito non ha le colonne `websites.fetch_images_from_url` e `fetch_images_timeout`, quindi le chiamate che arrivano alla ricerca del sito rispondono 500; `/get_article_by_title` legge `article.news_id`, inesistente su `Articles`.
- `/news` aggiunge `Post_topics`/`Article_topics` ma li committa solo nel ramo del sentiment (non verificato).
- `/register`: `profession` è letto solo se `daily_activity_level` è presente; un nome utente duplicato con email diversa risponde HTTP 200 con `{"status": 404}`.

- `POST /reaction`: legge tutte le righe di `post_sentiment` del post, comprese quelle aggiunte da reazioni precedenti, e ne scrive una nuova per ognuna: le righe raddoppiano a ogni reazione (13 reazioni su un post = 8192 righe; una richiesta ha impiegato 93 s). La baseline usa una copia privata del server con la lettura filtrata a `is_reaction=0` (vedi Q-5).
- L'agente rule-based non segue mai: probabilità di follow a 0 con `YClientBase`, e `FakeAgent.follow` rifiuta gli interi numpy.
- `YClientWithPages` citato nella configurazione non esiste nell'albero del client.

## Comportamento con input non validi

- Molte rotte rispondono 500 (pagina HTML generica) invece di 400 per chiavi mancanti, utenti o post inesistenti, valori non numerici (`/get_user_id`, `/timeline`, `/update_time`, `/follow`, `/followers`, `/reaction`, `/cast_preference`, `/get_stress_reward`, `/image_post`, ...).
- Alcune rotte riportano l'errore nel corpo JSON con HTTP 200 (`/image_post`, `/get_image_post`, `/get_user_from_post`, `/get_username_from_post`, `/report` con tipo non valido).
- `/set_user_opinions` risponde 400 con il testo dell'eccezione Python (per esempio "could not convert string to float").
- `/read` con `uid` nullo o non numerico risponde 500 (violazione NOT NULL su `recommendations.user_id`); con `similar_users_*` e `uid` sconosciuto risponde 500.
- `/change_db` con errore include un traceback con percorsi assoluti (normalizzati nei golden).
- `/shutdown` risponde sempre 500 con il client di test (manca `werkzeug.server.shutdown`).

- `tests/test_length_enforcement.py` del riferimento (commit `7339e56`): 3 test su 6 falliscono (`test_enforce_text_limits_comment_trims_when_over_limit`, `test_enforce_text_limits_post_uses_post_caps`, `test_clean_text_preserves_period_spacing_and_hyphen`): l'agente "nudo" non ha `emotions`, che `_strip_trailing_emotion_fragment` legge. L'agente vero lo ha sempre dalla configurazione; il porting (`tests/test_length_enforcement.py`) lo imposta e i 6 test passano.

- `agents.thread_browse_mode` assente dalla configurazione: l'agente di riferimento calcola `str(None).strip()`, cioè la stringa `"None"`, che il suo stesso codice legge come "spento" (`mode in ["off", "disabled", "none"]`). Con la chiave assente la navigazione dei thread non parte mai (0 chiamate al modello su 1.387 nella baseline `stub_model`, commento sul post di partenza); con la chiave presente (`llm`, `hybrid_llm`) parte. Il default dichiarato nel codice (`"llm"`) non è quello effettivo.
