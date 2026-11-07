# Scenari baseline del riferimento (YServerReddit + YClientReddit)

Misure del riferimento con due scenari fissi, 100 agenti x 3 giorni simulati (24 slot al giorno), 3 seed ciascuno,
prodotte da `tools/run_baseline.py`. I numeri sono in `baseline-metrics.json`; questo file dice come sono
ottenuti, come rifarli e cosa è emerso. Il riferimento non è mai modificato (vedi "Patch e wrapper").

## Come rieseguire

```
python tools/run_baseline.py --reference-server <REF>/YServerReddit --reference-client <REF>/YClientReddit \
    --all --agents 100 --days 3 --out <RUNS> --metrics-json tests/parity/baseline-metrics.json
```

`--all` esegue in sequenza `rule_based` e `stub_model` x seed 1, 2, 3, poi ripete ogni coppia (scenario, seed) una
seconda volta (`seed<N>_repeat`) per il controllo di riproducibilità esatta (`--no-repro` lo salta). Durata totale
circa 15 minuti su 2 CPU (7 per le 6 esecuzioni dei seed, 8 per le ripetizioni).

Singola esecuzione: `--scenario {rule_based,stub_model} --seed N [--agents 100] [--days 3]`. Per rigenerare il JSON da
esecuzioni già fatte: `--aggregate-only --out <RUNS> --metrics-json ...`. Altre opzioni: `--no-repro`, `--timeout S`
(limite per esecuzione, default 3000 s), `--unpatched` e `--no-server-seed` (vedi sotto, servono solo a mostrare il
comportamento originale), `--dump-prompts` (debug: lo stub registra ogni prompt).

Layout di `<RUNS>`: `<scenario>/seed<N>[_repeat]/` con `server.db` (database del server), `_server.log` (una riga JSON per
richiesta), `client.out`, `server.out`, `stub_calls.jsonl`, `metrics.json`, `server_config.json`, `client/config.json`;
inoltre `_server_copy/` (copia privata del server, vedi "Patch") e `_nltk_data/`. Richiede solo le dipendenze già
installate per il riferimento (Flask, SQLAlchemy, langchain-openai, nltk, vaderSentiment, Faker, numpy, ...). Nessuna rete.

## Architettura di una esecuzione

Un processo per componente, tutto su `127.0.0.1` con porte libere scelte all'avvio:

1. `tools/stub_llm_server.py` (sempre avviato; nello scenario `rule_based` serve a dimostrare che le chiamate LLM sono 0);
2. il server di riferimento (`y_server`), in un processo reale con thread (Werkzeug), database SQLite privato copiato da
   `data_schema/database_clean_server.db`, stessa inizializzazione di `y_server_run.start_server` salvo `nltk.download`;
3. un solo client di riferimento, `YClientBase` come punto di ingresso di libreria (stesso cablaggio di
   `scripts/run_forum_simulation.py` e di `y_client.py`): `create_initial_population()` + `run_simulation()`.

Content recsys `ReverseChronoFollowersPopularity`, follow recsys `PreferentialAttachment(leaning_bias=1.5)` (default di
`y_client.py`). Le metriche sono estratte dal database del server a fine esecuzione.

## Configurazione

Base: `config_files/config.json` del client e `config_files/exp_config.json` del server di riferimento. Tutto il resto
(orari di attività, `daily_actions`, `round_actions` 1-3, interessi, Big Five, `attention_window` 336,
`reading_from_follower_ratio` 0.6, `max_length_thread_reading` 4, `probability_of_daily_follow` 0.1,
`percentage_new_agents_iteration` 0.07, `percentage_removed_agents_iteration` 0.014, `visibility_rounds` 36, limiti di
lunghezza dei commenti, ...) è il valore del riferimento. Sostituzioni:

| Chiave | Valore | Motivo |
|---|---|---|
| `simulation.client` | `YClientBase` | il default `YClientWithPages` non esiste in questo client |
| `simulation.days`, `slots`, `starting_agents` | 3, 24, 100 | scenario richiesto |
| `simulation.actions_likelihood.image`, `.share_link` | 0.0 | senza feed e immagini (offline) sarebbero azioni nulle; i pesi di `post` 0.2, `comment` 0.5, `read` 0.2, `search` 0.1 restano quelli del riferimento (`share` e `cast` sono già 0) |
| `simulation.emotion_annotation` | `false` | annotazione emozioni disattivata (anche lato server) |
| `agents.llm_agents` | `[null]` (rule_based) / `["stubllm"]` (stub_model) | `[null]` seleziona `FakeAgent` (`_rule_based_agents_enabled`) |
| `agents.llm_v_agent` | `["stubllm"]` | mai usato (immagini spente) |
| `agents.memory_run_id` | `baseline_<scenario>_s<seed>` | senza, il client estrae un `uuid4` per processo (vedi Riproducibilità) |
| `servers.api`, `servers.llm`, `servers.llm_v` | porte locali | `llm` punta allo stub: `http://127.0.0.1:<porta>/v1` |
| server: `toxicity_annotation` | `false`, `perspective_api` `null` | nessun modello pesante (detoxify/Perspective) |
| server: `emotion_annotation` | `false` | |
| server: `sentiment_annotation` | `true` | VADER, funziona offline (vedi sotto) |
| server: `database_uri`, `data_path`, `host`, `port` | locali alla cartella della run | |

Il server mantiene `modules: ["news","voting","image","image_post"]`. Il lessico VADER: `nltk.download` richiede la rete,
quindi `run_baseline.py` impacchetta in `<RUNS>/_nltk_data` il file `vader_lexicon.txt` distribuito con il pacchetto
`vaderSentiment` (stesso lessico) e lo rende visibile al server con `NLTK_DATA`.

Effetto delle ore di attività del riferimento: per slot sono attivi `max(int(N x p_ora), 1)` agenti, con `p_ora` tra 0.017 e
0.032, quindi 1-3 agenti su 100 per slot, circa 40 agenti distinti al giorno e circa 90 eventi al giorno (post +
commenti + reazioni). L'attività è bassa per costruzione: è il default del riferimento.

### Scenario `rule_based`

Agenti `FakeAgent`: nessuna chiamata LLM (verificato: 0 chiamate allo stub in tutte le esecuzioni). Il testo di post e
commenti è costante (`"sample post"`, `"comment"`), la reazione è `like`/`dislike` a sorte (`Faker.random_element`),
`hashtags`/`mentions`/`emotions` sono sempre `None`. Conseguenze: 2 testi distinti per esecuzione, sentiment del testo
sempre 0, nessun hashtag, menzione o segnalazione, e nessun follow (vedi "Anomalie").

### Scenario `stub_model`

Agenti `Agent` (LLM), con ogni chiamata LLM risposta da `tools/stub_llm_server.py`: un server HTTP
OpenAI-compatibile (solo libreria standard) su `POST /v1/chat/completions`, raggiunto dal client via `langchain-openai`
(`ChatOpenAI`). Il nome del modello (`stubllm`) non contiene `:` e la porta non è 11434, per non far scegliere al client
il ramo Ollama. Come risponde:

- il prompt è classificato con poche regex in 20 "tipi" (scelta azione, titolo+corpo del post, 5 stili di commento,
  numero di stile, sì/no di reazione, follow, unfollow, segnalazione, azione su menzione, 4 JSON di memoria, ...), ricavati
  registrando i prompt reali del client; nelle esecuzioni finali nessun prompt è rimasto non classificato;
- la risposta è una funzione pura del prompt: `sha256(system + user + k)`, con `k` il numero d'ordine con cui lo stesso
  identico prompt arriva (senza `k` tutti i prompt identici, per esempio `COMMENT,NONE,COMMENT`, avrebbero sempre la stessa
  risposta); l'azione è scelta uniformemente tra le parole offerte nel prompt;
- testi: gabbie fisse (titoli e corpi costruiti sull'interesse nominato nel prompt, alcuni con `#hashtag`; risposte con,
  una volta su otto, una `@menzione` dell'autore a cui si risponde). Hashtag e menzioni sono quindi guidati dallo stub,
  non dal comportamento di un modello.

Per esecuzione: 1150-1350 chiamate LLM (azioni ~330, sì/no di reazione ~145, follow/unfollow ~210, JSON di memoria ~260,
stili ~105, post ~60, commenti ~100, segnalazioni ~40, azioni su menzione ~16).

## Seed e riproducibilità

Il riferimento non imposta nessun seed. `run_baseline.py` applica:

- client: `PYTHONHASHSEED=<seed>` (gli `set` di stringhe cambiano ordine tra processi, e `generate_user` campiona da un
  `set`), poi, prima di importare il riferimento, `random.seed`, `numpy.random.seed` e `Faker.seed` (Faker ha un suo flusso
  casuale, e genera nomi, età e scelte degli agenti);
- server: il server NON è privo di casualità. Quattro rotte usano `ORDER BY random()` di SQLite (cinque punti: `/read`
  due volte, `/search`, `/read_mentions`, i suggerimenti di follow); `random()` di SQLite non è inizializzabile. Il processo server
  registra, con un listener `connect` di SQLAlchemy dentro `run_baseline.py`, una funzione SQL `random()` che sovrascrive
  quella di SQLite con un generatore Python inizializzato col seed (stesso intervallo, stessa semantica uniforme);
- client: `agents.memory_run_id` fissato (vedi tabella).

**Risultato: con un solo client, a parità di seed due esecuzioni producono lo stesso database, riga per riga.** Controllato
su tutte le 6 coppie (scenario, seed): sha256 del contenuto di tutte le tabelle del server, ordinate per chiave
primaria, identico tra esecuzione e ripetizione (`_reproducibility` in `baseline-metrics.json`); seed diversi producono
database diversi. Il confronto esclude `simulation_client` (pid del client e orari) e le colonne DATETIME
(`memory_items.created_at/updated_at`, orari di sistema); il numero di richieste può differire di 1-3 tra due esecuzioni
(heartbeat a tempo, senza effetto sul contenuto).

Condizioni: client unico; stessi seed; stesse versioni delle librerie (Python 3.13.18, numpy 2.5.3, Faker 40.44.0, ...,
elencate in `_meta.versions`; un'altra versione cambia i flussi casuali e quindi l'impronta); server con `random()` seminato.
Senza le ultime due precauzioni (esecuzioni di sviluppo, non incluse nel JSON) lo scenario `stub_model` con seed 1 non è
riproducibile:

- 5 esecuzioni con `random()` del server non seminato e `memory_run_id` casuale: post 48, 54, 51, 63, 56 (media 54.4,
  dev. std 5.7); commenti 88, 83, 88, 87, 89 (std 2.3); reazioni 104, 101, 95, 104, 113 (std 6.5); follow 17, 14, 14, 17, 12
  (std 2.2). La prima divergenza tra due esecuzioni è un prompt `mention_action`: `/read_mentions` ha scelto un'altra
  menzione tra quelle in attesa;
- con `random()` seminato ma `memory_run_id` casuale i contenuti sono uguali e restano diversi solo `run_id` nelle
  tabelle `memory_*` e `post.client_action_id` (hash che contiene il `run_id`).

Lo scenario `rule_based` era riproducibile anche senza seminare il server (in sviluppo, 2 esecuzioni identiche di seed 1, e
l'impronta di seed 1 è la stessa con server non seminato e seminato): nelle sue esecuzioni nessuna delle rotte con
`random()` sembra spostare il risultato.

## Risultati

Media e deviazione standard campionaria (ddof=1) sui 3 seed; il JSON ha anche tutti gli altri valori (reazioni per tipo,
segnalazioni per tipo, attività per giorno e per slot, distribuzioni per utente, richieste per rotta, tempi, ...).
Le distribuzioni per utente riportano media/std/gini sugli utenti registrati (inclusi i 7-9 aggiunti durante la
simulazione; `users_registered` 107-109, `users_left` 3).

| Metrica | rule_based media (std) | stub_model media (std) |
|---|---|---|
| post (`comment_to = -1`) | 40.3 (8.7) | 43.3 (8.0) |
| commenti (`comment_to != -1`) | 97.3 (8.1) | 79.3 (8.6) |
| reazioni (tutte) | 138.7 (10.1): like 67.0 / dislike 71.7 | 106.3 (7.2): like 63.3 / dislike 43.0 |
| follow / unfollow | 0 / 0 | 13.3 (8.1) / 1.3 (0.6) |
| usi di hashtag | 0 | 22.3 (4.7) |
| menzioni | 0 | 79.3 (8.6) (una per commento: vedi sotto) |
| segnalazioni | 0 | 3.3 (1.5) |
| profondità thread, media su tutti i thread | 0.19 (0.05) | 0.28 (0.05) |
| profondità thread, massima | 4.0 (1.0) | 3.7 (0.6) |
| thread con almeno un commento | 3.0 (1.0) | 5.7 (1.2) |
| thread più grande (messaggi) | 58.0 (16.5) | 40.7 (7.5) |
| post per utente: media / std / gini | 0.38 / 0.72 / 0.77 | 0.40 / 0.75 / 0.78 |
| quota di agenti con almeno un'azione | 0.671 (0.021) | 0.632 (0.013) |
| in-degree dei follower: media / max / gini | 0 / 0 / 0 | 0.11 / 4.7 / 0.97 |
| sentiment VADER, composto medio dei testi | 0.000 | 0.273 (0.021) |
| eventi per giorno 1 / 2 / 3 (post+commenti+reazioni+follow+unfollow) | 87 / 98 / 92 | 87 / 86 / 71 |
| tempo di esecuzione (72 round) | 34.0 s (1.4), 2.1 round/s | 103.1 s (6.7), 0.70 round/s |
| richieste HTTP al server | 3829 (142), circa 110 al secondo | 10006 (755), circa 97 al secondo |
| chiamate LLM | 0 | 1264 (102) |

Tempi per esecuzione (secondi, comprese le ripetizioni): rule_based 32-50, stub_model 96-111, con server, stub e client
sulla stessa macchina a 2 CPU. Il client è sequenziale: in media 9-10 ms per richiesta HTTP (server e stub inclusi). Non è
stato fatto profiling.

## Patch e wrapper (il riferimento non è toccato)

Tutto vive in `run_baseline.py`; nessun file del riferimento è scritto (i `.pyc` sono disattivati e stato e log vanno in `--out`).

1. **Patch di una riga, su una copia privata del server** (`<RUNS>/_server_copy`): in `POST /reaction` la lettura di
   `Post_Sentiment` per il post filtra `is_reaction=0`. Senza la patch si ha la crescita esponenziale descritta in
   "Anomalie, A". Il punto è verificato (deve comparire esattamente una volta) e `--unpatched` lancia il server originale.
2. Seed del client e di `random()` nel server, `memory_run_id` e lessico VADER: sopra.
3. `simulation.client = YClientBase`, azioni `image`/`share_link` a 0: nella tabella di configurazione.

## Anomalie del riferimento incontrate (da aggiungere a `reference-anomalies.md`, decisione per Q-4)

**A. Crescita esponenziale di `post_sentiment` in `POST /reaction`** (patchata nelle misure). La rotta legge TUTTE le righe
`Post_Sentiment` del post, comprese quelle aggiunte dalle reazioni precedenti, e ne scrive una nuova per ciascuna: le righe
di un post raddoppiano a ogni reazione. Misurato in una esecuzione di sviluppo senza patch (rule_based, seed 1, 100 agenti,
1 giorno): 41 reazioni hanno prodotto 11 429 righe; un post con 13 reazioni ne aveva 8 192 (= 2^13) e una singola richiesta
`/reaction` ha impiegato 92.7 s. Con 3 giorni la simulazione non finisce in tempi ragionevoli (una ventina di reazioni
sullo stesso post sono già milioni di righe). Le righe di reazione falsano anche ogni media di sentiment che le includa
(per questo la metrica del JSON `sentiment_compound_mean_text` usa solo le righe di testo, `is_reaction = 0`). Decisione
da prendere per YForum: non replicare.

**B. Il percorso rule-based non produce mai follow.** Due cause indipendenti: (1) `probability_of_daily_follow` (e
`..._secondary_follow`, `..._follow_back`) vengono lette dalla config solo nell'inizializzazione "web"; con
`YClientBase` restano al default di classe 0.0 e `FakeAgent.select_action` salta il ramo FOLLOW; (2) anche se fossero
positive, `FakeAgent.follow` esegue la richiesta solo se `isinstance(target, int)`, ma il bersaglio arriva da
`np.random.choice` ed è `numpy.int64`, quindi non è un `int`. Risultato: 0 richieste `/follow` e nessuna richiesta di
suggerimenti in tutte le esecuzioni `rule_based`. Gli agenti LLM seguono (ramo senza questi controlli). Chi usa lo scenario
`rule_based` come riferimento di parità non ha quindi nessun dato su follow/unfollow, in-degree, hashtag, menzioni,
segnalazioni e sentiment del testo: per questi serve `stub_model`.

**C. `ORDER BY random()` non inizializzabile in quattro rotte del server** (`/read`, `/search`, `/read_mentions`, suggerimenti
di follow): rende non riproducibile il riferimento, vedi Riproducibilità. YForum non può essere confrontato esecuzione per
esecuzione senza una sorgente casuale esplicita.

**D. `uuid4` per processo nel client** (`memory_run_id`), salvato nelle tabelle `memory_*` e mescolato in
`post.client_action_id` dei commenti LLM. Fissabile da config (`agents.memory_run_id`).

**E. `y_server_run.start_server` chiama `nltk.download("vader_lexicon")`**; senza rete il lessico manca e
`SentimentIntensityAnalyzer()` solleva `LookupError` (la rotta `/post` con `sentiment_annotation` attivo fallirebbe).

**F. `config_files/config.json` del client indica `simulation.client = YClientWithPages`**, classe che in questo albero non
esiste (`y_client.py` darebbe `AttributeError`); si usa `YClientBase`, come fa `scripts/run_forum_simulation.py`.

**G. `/memory/get_context` risponde 500** (già in `reference-anomalies.md`): nello scenario `stub_model` ne arrivano circa 500
per esecuzione (2 976 su 6, 5% delle richieste); il client le tollera. In più `/memory/community/get` risponde 404
6 volte in tutto (primo digest). Nessun altro 4xx/5xx in nessuna esecuzione.

**Osservazioni (non errori)**: il client LLM aggiunge sempre l'autore del messaggio a cui risponde alle menzioni del commento
(`base_agent.py`, "Ensure the parent author is notified"): nello scenario `stub_model` `mentions` è quindi uguale a
`comments` (79.3 in media) e non misura le menzioni esplicite del testo. Sono queste righe a rendere decisivo l'ordine
casuale di `/read_mentions`. La tabella `follow` ha `user_id` = chi segue e `follower_id` = chi è seguito (già noto): l'in-degree del
JSON è calcolato di conseguenza, sull'ultima azione per coppia.

## Definizione delle metriche (chiavi del JSON)

`{scenario: {"1": {...}, "2": {...}, "3": {...}, "summary": {"mean": {...}, "std": {...}}}}`, più `_meta` (parametri, versioni,
patch, nota sulla std) e `_reproducibility`. Le chiavi di `summary` sono le foglie numeriche di ogni seed (le liste sono
indicizzate: `per_day.posts[0]`, `per_slot.total[17]`).

- `posts`, `comments`, `reactions_total`, `reactions_by_type`, `follows`, `unfollows`, `hashtag_uses` (righe di
  `post_hashtags`), `hashtags_distinct`, `mentions`, `reports`, `reports_by_type`, `moderation_comments`.
- `thread_depth_avg` (media su tutti i thread, radice a profondità 0, la risposta alla radice a 1), `thread_depth_max`,
  `thread_depth_avg_commented`, `comment_depth_avg`, `thread_size_avg/max`, `threads`, `threads_with_comments`.
- `posts_per_user`, `comments_per_user`, `items_per_user`: `{n, mean, std (popolazione), gini, max, median, p90, share_zero}`
  su tutti gli utenti registrati escluso `admin`.
- `per_day` e `per_slot` (24 ore): `posts, comments, reactions, follows, unfollows, total`, contate per giorno/ora del round.
- `agents_authored`, `agents_active_any`, `share_agents_authored`, `share_agents_active_any`,
  `share_initial_agents_active_any` (attivo = ha scritto, reagito o seguito almeno una volta).
- `follower_in_degree` (stessa forma di sopra), `follow_edges_final`.
- `sentiment_*`: da `post_sentiment` (solo post con argomento): `..._mean_text` (post e commenti) e `..._mean_all`
  (comprese le reazioni), `pos/neg` medi, `sentiment_rows`.
- `distinct_texts`, `distinct_text_share`, `users_registered`, `users_initial`, `users_left`, `rounds_in_db`.
- Esecuzione: `wall_seconds`, `rounds_simulated`, `rounds_per_second`, `requests_count` (da `_server.log`),
  `requests_per_second`, `requests_by_path_top`, `llm_calls`, `llm_calls_by_kind`, `server_patched`, `server_seeded`.
- Riproducibilità: `db_fingerprint`, `db_table_hashes`, `db_row_counts`, `db_fingerprint_masked_columns`.

## Limiti da conoscere prima di fissare soglie statistiche

1. **Solo 3 seed.** Con n = 3 la deviazione standard ha un intervallo di confidenza al 95% da circa 0.5x a 6x il valore
   misurato: le std di questo file sono ordini di grandezza, non soglie. Una esecuzione costa 35 s (rule_based) o ~110 s
   (stub_model): 10-20 seed per scenario sono alla portata e vanno fatti prima di fissare le soglie.
2. **Conteggi piccoli e code lunghe.** 100 agenti, 1-3 attivi per slot: ~40 post, ~80-100 commenti, ~100-140 reazioni per
   esecuzione. Coefficienti di variazione tra seed: reazioni 7%, commenti 8-11%, post 19-22%, follow 61% (stub_model), segnalazioni
   46%, profondità media 16-26%. Gli eventi rari (follow, unfollow, segnalazioni, hashtag) hanno un rumore da Poisson che
   da solo richiede soglie larghe. Il tetto è lo stesso per qualunque porting.
3. **Concentrazione.** Il recsys di popolarità fa convergere i commenti su pochi thread (thread più grande: 47-77 messaggi in
   `rule_based`, 32-45 in `stub_model`, su 2-7 thread con commenti): profondità e dimensione dei thread dipendono da uno o due
   thread per esecuzione. Gini dei post per utente 0.7-0.8, dell'in-degree 0.96-0.99.
4. **Solo 3 giorni, nessuno stato stazionario.** I conteggi per giorno cambiano da un giorno all'altro (in `stub_model` i commenti
   passano da 32 a 21 al giorno, in `rule_based` i post da 11 a 16); le metriche per giorno e per slot (std per slot tra 0.6 e
   8 eventi su una media di 4-19) sono utili solo come forma, non per soglie fini. La popolazione cambia durante la
   simulazione (+2-3 agenti al giorno, -1): i denominatori per utente includono i nuovi.
5. **`rule_based` è degenere per i testi e per i follow** (anomalie B e testo costante): non dice nulla su follow, hashtag,
   menzioni, segnalazioni, sentiment.
6. **`stub_model` misura i percorsi di codice, non il comportamento di un modello.** Le scelte (azione, sì/no, stile) sono
   uniformi sulle opzioni e guidate da un hash del prompt, i testi sono gabbie: hashtag, menzioni, sentiment, testi distinti,
   segnalazioni (10% di una lista fissa) e proporzione like/dislike sono artefatti dello stub. Poiché la risposta dipende
   dall'hash del prompt, un solo carattere diverso nei prompt di YForum sposta la traiettoria: il confronto va fatto sulle
   distribuzioni su molti seed, non esecuzione per esecuzione, anche se i prompt di YForum fossero identici (l'ordine dei flussi
   casuali del porting Ray non sarà quello del riferimento).
7. **Il riferimento misurato è patchato** (anomalia A) e con `image`/`share_link` a 0: i percorsi di notizie e immagini non sono
   coperti. Il server di riferimento originale non completa questi scenari.
8. **La riproducibilità esatta vale a parità di versioni** (Python, numpy, Faker) e con un solo client; con più client il
   server si sincronizza sui round ma l'ordine delle richieste non è più determinato.
9. `requests_count` può differire di 1-3 tra due esecuzioni identiche (heartbeat a tempo); `wall_seconds` dipende dalla macchina.
