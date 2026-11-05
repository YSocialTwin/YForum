# Annotazioni: chi le calcola, con quale funzione, con quali dipendenze (F7)

Ricavato dai sorgenti del riferimento (`YServerReddit` `efc237a`, `YClientReddit` `7339e56`). Il file non esisteva in F0: lo si produce
qui, prima del codice. Il confine di responsabilità del riferimento è mantenuto: **il client calcola** emozioni, hashtag, menzioni e
topic e li manda nel corpo della richiesta; **il server calcola** il sentiment VADER e la tossicità e **scrive** tutte le tabelle.

Tutte le annotazioni di testo dipendono da tre interruttori del server (`simulation` del file di configurazione del server; in
`wsgi.py` del riferimento `toxicity_annotation`, `sentiment_annotation`, `emotion_annotation`, tutti falsi per impostazione
predefinita). L'annotazione delle emozioni ha anche l'interruttore del client (`simulation.emotion_annotation`, vero di default nel client).

| Annotazione | Chi la calcola | Funzione del riferimento | Dipendenze | Tabella | Funzione in YForum |
|---|---|---|---|---|---|
| Sentiment VADER (`pos`, `neg`, `neu`, `compound`) per topic | server | `content_analysis/textual_data.py::vader_sentiment` (`nltk.sentiment.SentimentIntensityAnalyzer().polarity_scores`), righe scritte da `routes/content_management.py` (`/post`, `/comment`) | `nltk` con il lessico `vader_lexicon` (scaricato da nltk al primo uso; senza rete l'analizzatore non si crea e la richiesta fallisce con 500) | `post_sentiment` (una riga per topic del post; i commenti ereditano i topic della radice e portano `sentiment_parent` = `pos`/`neg`/`neu` secondo il `compound` del genitore, soglie ±0,05) | `YForum/YServer/annotation/textual_data.py::vader_sentiment` (copia), scritture in `PostService` |
| Lettura del sentiment di un utente per topic | server | `/get_sentiment` (`content_management.py`): ultima riga per `user_id` e topic, soglie ±0,05 → `positive`/`negative`/`neutral` | nessuna | `post_sentiment`, `interests` | `InterestService.get_sentiment` |
| Tossicità | server | `textual_data.py::toxicity`: con `perspective_api` la chiave va a `PerspectiveAPI(...).score(...)` con 8 attributi; senza, `_detoxify_scores` (`Detoxify("original")`, un solo scorer per processo, cache in `YSOCIAL_MODEL_CACHE_DIR`); `_persist_toxicity_scores` | `detoxify` (e quindi `torch`, `transformers`) oppure `perspective`; **comportamento di ripiego**: qualunque eccezione (modello mancante, rete) è stampata e il post resta **senza** riga di tossicità, la richiesta non fallisce | `post_toxicity` (una riga per post/commento; `profanity` = `obscene`, `flirtation` = 0 con detoxify, `severe_toxicity` ripiega su `toxicity`) | `annotation/textual_data.py::toxicity`, `detoxify_scores`, `toxicity_values` (copie); calcolo nel pool di annotazione |
| Emozioni (28 etichette GoEmotions) | **client** (risposta del modello, seconda chiamata dell'handler); il server controlla | client: `Agent.__clean_emotion`, `_extract_emotion_chat_content`, `_looks_like_emotion_payload`, `__clean_text`/`_strip_trailing_emotion_fragment`; server: `_looks_like_emotion_payload` (rifiuta come testo un'emozione) e ricerca dell'etichetta in `emotions` | nessuna (regola di parsing: separatori `' " * : [ ] ,` e spazio, solo etichette della tassonomia, `config["posts"]["emotions"]`) | `emotions` (28 righe seminate), `post_emotions` (solo etichette esistenti, solo con `emotion_annotation`) | metodi copiati alla lettera in `YClient/llm_agent/reference_methods.py` (F6); scrittura in `PostService._annotate_emotions` |
| Hashtag | client estrae, server normalizza e scrive | client `Agent.__extract_components` (`HASHTAG_PATTERN`); `hashtag_text.normalize_hashtag` (identico nei due repository); il server scarta i tag più corti di 3 caratteri nei post (di 1 nei commenti) e confronta senza maiuscole | nessuna | `hashtags`, `post_hashtags` | `YForum/hashtag_text.py` (F3), `reference_methods.py`, `PostService` |
| Menzioni | client estrae (`@\w+`), server risolve | client `Agent.__extract_components`; server `/post` e `/comment`: utente esistente → riga in `mentions`, altrimenti la menzione è tolta dal testo (un commento che resta di una parola sola è cancellato) | nessuna | `mentions` | come sopra |
| Topic del post | client sceglie, server scrive | client `topic_sampling.pick_topic_index` (campionamento pesato su `count`, un solo topic per post) su `/get_user_interests`; server `Post_topics` | `numpy` | `post_topics` (un topic per post; ogni commento copia quelli della radice) | `YForum/YClient/topic_sampling.py` (F5), `PostService` |
| Tossicità/sentiment/emozioni di notizie e immagini | server | `news_management.py`, `image_management.py`, `image_post_management.py` (stessi helper) | idem; l'immagine ha anche il descrittore del modello visivo (`Annotator`, client) | idem | **F10** (fuori da F7) |

## Come YForum rispetta il confine

* Le funzioni di annotazione sono copie con provenienza (`docs/provenance.md`): `annotation/textual_data.py` per sentiment e tossicità,
  i metodi del client in `reference_methods.py`. `scripts/annotation_parity.py` esegue le funzioni del riferimento (dai suoi sorgenti,
  in un processo separato) e quelle di YForum su un corpus fisso e confronta le uscite.
* Il server calcola, il client manda: i campi `emotions`, `hashtags`, `mentions`, `topics` arrivano nel corpo dell'azione come nel riferimento.
* **Pool di annotazione**: il sentiment è calcolato subito nella richiesta (serve alle richieste successive dello stesso round: sentiment del
  genitore, `/get_sentiment`); la tossicità, che nessuna rotta rilegge, va a un pool di worker con coda limitata (un solo scorer per processo,
  caricato al primo uso). Le righe di `post_toxicity` sono scritte nell'ordine di arrivo quando il lotto di azioni finisce (`drain`): la barriera
  del round aspetta la fine delle annotazioni del round e il contenuto del database non dipende dallo scheduling dei worker (Q-38).
* Senza i pacchetti opzionali il comportamento è quello di ripiego del riferimento: nessuna riga di tossicità, nessun errore.
