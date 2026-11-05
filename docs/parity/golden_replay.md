# Replay delle tracce d'oro contro YForum (F3)

`tests/support/route_client.py` mappa `(metodo, percorso, corpo JSON)` dell'API HTTP del riferimento sulle chiamate ai servizi di
un `ForumServerCore` in-process e restituisce `(stato, corpo)` nella forma del riferimento. `tests/support/golden_replay.py`
invia ogni passo di `tests/golden/<gruppo>/requests.json` e confronta; `tests/test_golden_replay.py` è il test.

## Mappatura degli identificatori (dichiarata)

Le tracce hanno id interi, YForum ha UUID (D-1). La mappa è `YForum/legacy_ids.py`: `legacy_id(tabella, n)`.

* richieste: un intero (o una stringa di sole cifre) in un campo id (`user_id`, `target`, `follower_id` -> `user_mgmt`; `post_id` ->
  `post`; `tid`, `joined_on` -> `rounds`; elementi di `topics` -> `interests`) diventa `legacy_id(tabella, n)`; `-1` diventa il
  sentinella `'-1'`; qualunque altro valore (`null`, `"abc"`, `"soon"`) passa invariato e viene rifiutato come dal riferimento;
* generatore: `ids.set_table_factory` installa un generatore che assegna alla riga nuova di una tabella l'UUID dell'intero
  `max(id intero della tabella) + 1`: è ciò che fa l'autoincrement del riferimento (anche dopo una cancellazione), quindi la
  n-esima riga di una tabella ha l'UUID dell'intero n; la riga `Admin` (id 1) che il database pulito del riferimento già contiene è
  inserita all'avvio dall'adattatore;
* risposte e righe del database: ogni stringa che si decodifica come id legacy torna intera (`decode_legacy_id`), `'-1'` torna `-1`,
  `seq` è tolto; le chiavi che il riferimento non invia (l'id creato: `id` di `/register`, `post_id` di `/post`, `reaction_id`,
  `follow_id`, `report_id`) sono tolte.

## Regole di confronto (Q-4)

* stato 5xx nel riferimento: basta un 5xx (il corpo è una pagina HTML); 405: basta un 405 (metodo non ammesso da `routes.csv`);
* ogni altro stato: stato uguale e corpo JSON uguale, modulo la mappatura.

## Cosa si riproduce

Tutti i passi (normali e limite) delle rotte con `phase == F3` in `routes.csv`, compresi quelli del seme (`s00_seed`) che ogni
gruppo ripete, più `/reset` e `/shutdown`. I passi delle rotte di fasi successive sono saltati e contati come tali (nessun effetto
sulle rotte di F3, salvo `/reset`).

## Database finale (limiti)

`snapshot_differences` confronta le tabelle `user_mgmt`, `post`, `follow`, `reactions`, `reported`, `hashtags`, `post_hashtags`,
`post_topics`, `mentions` con `db_snapshot.json`, modulo la mappatura. Esclusi, perché li cambiano rotte di altre fasi: la colonna
`user_mgmt.left_on` (`/churn`, F8), i post creati da rotte di fasi successive
(`image_post_id`, `image_id`, `shared_from`, `news_id` valorizzati) con le righe che vi si collegano e gli hashtag usati solo da
quelli, le righe di `reactions` con `post_id` non numerico (DV-1). Le altre tabelle (`recommendations`, `user_interest`,
`memory_*`, `voting`, ...) appartengono a fasi successive.

## Rotte di F4 (aggiunte con la fase F4)

Il replay serve anche le rotte con `phase == F4`: `/read`, `/search`, `/read_mentions`, `/follow_suggestions`. Differenze di metodo:

* `uid` è un campo id (utente). Le chiavi dei dizionari della risposta (`/follow_suggestions`) che sono id sono mappate agli interi
  come stringhe JSON (`"12"`). `legacy_round_ids` è acceso sul repository dei recommender: le tracce mandano numeri di round che
  nessun `/update_time` ha creato e i recommender li contano per il loro numero.
* I passi `setup ...` di `/set_interests` e `/set_user_interests` (rotte di F8) non sono serviti, ma i loro effetti (righe di
  `interests` e `user_interest`) sono scritti nelle tabelle da `RouteClient.apply_setup`, perché `common_interests` e
  `common_user_interests` li leggono. Gli altri passi di quelle rotte restano saltati.
* `/follow_suggestions`: le probabilità si confrontano con tolleranza 1e-9, non per uguaglianza. Motivo, verificato rieseguendo il
  riferimento sulla stessa sequenza di passi: la somma dei valori dipende dall'ordine del dizionario (casuale per `random`) e il
  riferimento oggi risponde `0.33333333333333337` dove la traccia registrata ha `0.3333333333333333` (la registrazione normalizza
  i float). Le chiavi e i valori coincidono entro 1e-9.
* Il database finale confronta anche `mentions` (con `answered`) e `recommendations`: `post_ids` (separati da `|`) e `round` mappati
  agli interi (il numero del round è il suo `seq`), le righe di utenti inesistenti sono tolte dalla traccia e le altre rinumerate (DV-3).


## F9: memoria e registro delle decisioni

Le rotte `/memory/*` e `/log/agent_decision` sono riprodotte come le altre (`tests/support/route_client.py`). Differenze di mappatura:

* i round di `/memory/*` sono gli interi dell'orologio (non id di round): `round_id` non è tradotto (`MEMORY_ID_FIELDS`);
* gli id di utenti, post, elementi ed eventi sono tradotti come altrove, anche dentro le stringhe (testi degli eventi, colonne JSON): `to_reference_text`;
* il replay imposta `memory_reference_get_context_500`: il riferimento risponde 500 a `get_context` con `other_user_id` (DV-13);
* tre passi di `/memory/search` differiscono per costruzione (DV-12): con id UUID i testi degli eventi contano i token e la lunghezza in modo diverso.


## F10: notizie e immagini

Le rotte `/news`, `/get_article`, `/get_article_by_title`, `/share`, `/image_post`, `/get_image_post` e `/comment_image` sono riprodotte come le altre. Differenze di mappatura:

* `fetched_on` è un round, `article_id` è una riga di `articles` (`ID_FIELDS`);
* sullo schema pulito il riferimento risponde 500 a ogni `/news` che non sia il rifiuto 422 e a `/get_article_by_title` con un titolo esistente: il replay imposta `news_reference_schema_500` e `news_reference_title_500` (DV-15), cosi' i 10 passi di `/news`, i 3 di `/get_article_by_title`, i 6 di `/get_article` e i 2 di `/share` coincidono senza passi dichiarati;
* il database finale confronta anche `image_posts` e `images` (senza la colonna `article_id`, DV-16: il riferimento conserva l'id di un articolo che non esiste);
* il confronto riga per riga di notizie, immagini, link condivisi e deduplica con un riferimento che ha le due colonne di `websites` è in `tests/test_news_differential.py`.
