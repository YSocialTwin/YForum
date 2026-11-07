
## Q-1 — Test rossi del riferimento (F0)

3 test di `YClientReddit/tests/test_length_enforcement.py` falliscono con
`AttributeError: 'Agent' object has no attribute 'emotions'`.
Domanda: difetto del riferimento o effetto delle versioni delle dipendenze?
Esito G0: confermata la raccomandazione (da riverificare sull'ambiente della persona con le dipendenze fissate; se falliscono anche lì restano esclusi dalla baseline).

## Q-2 — Ordinamento cronologico con UUID (D-1 = B)

Con identificatori UUID l'ordine per id non rappresenta l'ordine di inserimento, ma le
modalità di `/read` (rchrono, ecc.) e `/timeline` dipendono da quell'ordine.
Esito G0: accettata la proposta: UUID come chiave primaria più colonna `seq` (intero monotono assegnato dal server) per ordinamenti e spareggi; da formalizzare in F2/G2.

## Q-3 — Schema pulito del server senza colonne di `websites` (F0)

Esito G0 (nota della persona): il forum usa i feed RSS in modo diverso dal microblogging; da riesaminare in F10, non una correzione del riferimento in F0.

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


## Q-6 — Commit dei riferimenti non verificabile dai checkout (F1)

Il commit congelato di YSimulator (`2fc1721`) e di YDating (`7279981`) è quello indicato dalla persona per F1. I
checkout letti dall'agente non sono repository git (nessuna cartella `.git`), quindi il commit non si può
confermare da lì; i file di YDating che derivano da YSimulator citano `34f4187`, un commit più vecchio, e i file
interessati sono identici a parte i nomi.
Opzioni: A) registrare i commit indicati e fidarsi dello sha256 dei file (verificabile: `tests/test_provenance.py`
lo confronta con il checkout quando c'è); B) rieseguire `git log` sui repository veri prima di G1.
Raccomandazione: A, con B come controllo manuale quando si applicano le patch al repository vero.

## Q-7 — `ray_utils` non esiste in YSimulator (F1)

Il testo di F1 elenca `ray_utils` fra i moduli generici da copiare da YSimulator, ma `ray_utils.py` è nato in
YDating (imposta `RAY_AUTH_MODE=disabled` per le esecuzioni locali). Si copia da YDating (`docs/provenance.md`,
file identico). Opzioni: A) come fatto; B) scriverlo da zero. Raccomandazione: A.

## Q-8 — Tabella `rounds` in F1 (F1)

`rounds` ha `id` stringa UUID (D-1, come YDating e YSimulator) e un vincolo `UNIQUE(day, hour)`, che nel
riferimento (`Rounds`, id intero) non c'è: serve a rendere idempotente `get_or_create_round`. Le colonne
`day` e `hour` sono `NOT NULL` come nel riferimento. Il resto del modello dati è F2 e va a G2.
Raccomandazione: tenere il vincolo; se a G2 non piace si toglie con una migrazione.

## Q-9 — Chiavi di configurazione scritte dall'host (F1)

Gli schemi di `server_config.json` e `client_config.json` sono rigidi (`additionalProperties: false`) e in F1
contengono solo le chiavi del ciclo vuoto. YDating accetta in più le chiavi "specchio" che YSocial scrive nel
file (`platform_type`, `experiment_name`, `database_uri`, ...); l'elenco di quelle del forum non è in F0
(`docs/parity/config-keys.md` manca nel baseline ricevuto) e dipende da F12.
Opzioni: A) aggiungere le chiavi del forum in F2 (con l'inventario di `exp_config.json`) e quelle dell'host in
F12; B) accettare subito chiavi sconosciute con un avviso. Raccomandazione: A.

## Q-10 — Barriera e client scaduto (F1)

Il riferimento Flask (`time_management.py`) toglie i client scaduti e ricontrolla la barriera a ogni richiesta di tempo:
`test_sync_barrier.py::test_polling_the_clock_advances_when_the_missing_client_goes_stale` pretende che i client che
hanno già consegnato siano rilasciati quando quello mancante va in timeout. Il livello di coordinamento copiato da
YSimulator (e YDating) toglie i client scaduti in `get_instruction` ma non ricontrolla la barriera: quel test, portato
in `tests/test_sync_barrier.py`, falliva (anche `test_stale_client_is_removed_from_blocking_set`, perché `submit_actions`
non guardava i client scaduti).
Opzioni: A) lasciare il comportamento copiato (G1 non rispetterebbe l'equivalente di `test_sync_barrier` richiesto da §4);
B) `ForumServerCore._check_barrier_and_advance` toglie i client scaduti prima di ogni controllo e lo si chiama anche da
`get_instruction` (nel solo codice di YForum; i file copiati restano identici).
Scelta: B, perché è il contratto del riferimento. Nota per F5/F6: l'heartbeat parte solo fra uno slot e l'altro; se un
client resta più di `timeout_seconds` dentro uno slot (modelli lenti) viene dato per scaduto: servirà un heartbeat in un
thread a parte (stessa avvertenza del riferimento).

Esito G2 (2026-11-04): scelta B confermata, come implementata.


## Q-11 — `min_to_start` e client che hanno finito (F1)

Il test a 3 client di G1 ha mostrato un blocco del protocollo del riferimento: `get_instruction` risponde WAIT quando i
client *attivi* sono meno di `min_to_start`. Con `min_to_start` uguale al numero di client (l'uso consigliato, perché
nessuno entri in ritardo), il primo client che completa i suoi giorni porta gli attivi sotto la soglia e i client che non
hanno ancora chiesto l'istruzione dopo l'ultimo slot restano in WAIT per sempre (visto una volta su due in locale;
l'esito dipende dall'ordine con cui i client interrogano il server). Succede anche con client di durata diversa.
Opzioni: A) lasciare il comportamento del riferimento (G1 non sarebbe affidabile); B) contare fra i presenti anche i
client che hanno completato (non quelli rimossi per heartbeat scaduto, che restano fuori come nel riferimento);
C) usare `min_to_start` solo come condizione di avvio (dopo la prima volta non si controlla più).
Scelta provvisoria: B, nel solo codice di YForum (`YServer/server.py`; il livello di coordinamento copiato resta
identico), con test in `tests/test_server.py`. È una deviazione dal riferimento da confermare a G2; se la persona
preferisce A o C si cambia una riga. Lo stesso difetto è presente nel riferimento YSimulator e in YDating.

Esito G2 (2026-11-04): scelta B confermata, come implementata.


## Q-12 — Origine del tempo e rotte del tempo in Ray (F1)

Il riferimento parte dal round `day=0, hour=0` e conta le ore da 0 a 23 (`/current_time` su DB vuoto crea il round 0/0);
il livello di coordinamento copiato da YSimulator (D-3) parte da `day=1, slot=1` e conta gli slot da 1 a 24, come YDating.
In F1 si segue il livello copiato (rounds con giorno 1-based e ora 1-based), perché cambiarlo vorrebbe dire modificare
file che devono restare identici. Le righe di `rounds` che YWeb e le analisi leggono hanno quindi un'origine diversa dal
riferimento: va deciso a G2, insieme al contratto dei dati.
Opzioni: A) tenere 1-based e dichiararlo nel contratto dei dati; B) offset fisso nella scrittura di `rounds` (0-based
come il riferimento) tenendo il clock interno 1-based; C) variare `RoundManager` con una voce di provenienza.
Raccomandazione: B se YWeb legge `rounds` del forum con la stessa convenzione delle altre piattaforme del riferimento,
altrimenti A. Serve la tua scelta a G2.

Le sette rotte di F1 (`routes.csv`) diventano chiamate Ray e non hanno un URL: `/current_time` = `get_state()`,
`/register_client`, `/heartbeat`, `/complete_client`, `/deregister_client` = i metodi omonimi, `/submit_round` =
`submit_actions` (l'argomento `round_id` e gli errori 400/404/409 non esistono: il server non conosce il round del client,
che riceve sempre lo slot corrente da `get_instruction`), `/update_time` = nessun equivalente (l'orologio si muove solo con
la barriera; `force` serviva a riposizionarlo a mano). Il contratto è `tests/test_sync_barrier.py` (portato da
`YServerReddit/tests/test_sync_barrier.py`). Il replay dei golden `s10_time_users` per queste rotte (stati HTTP, payload) non
è fatto in F1 perché i payload non esistono più in Ray; se lo vuoi come test di contratto, serve un adattatore e la scelta di
Q-12 (A/B) prima.

Esito G2 (2026-11-04): scelta B. La tabella `rounds` si scrive da 0 (giorno 0, ora 0 per primo, come il riferimento) mentre l'orologio interno resta da 1; `seq` resta da 1. Implementato solo in codice YForum (i file copiati sono identici): `DAY_ORIGIN_OFFSET` in `YForum/YServer/database_adapter.py` converte in scrittura e in lettura; la migrazione degli database F1 (`schema_migrations.upgrade_f1_rounds`) sposta giorno e ora di una unità in giù una sola volta. Il convertitore dei database del riferimento non cambia (il riferimento è già da 0). Test aggiornati: `test_server.py`, `test_server_database.py`, `test_empty_cycle.py` (e il suo helper), `test_migrations.py`; nuovo test `test_rounds_are_stored_from_zero_...`.


## Q-13 — `/reset` e `/change_db` (F2)

Due anomalie del riferimento (`parity/reference-anomalies.md`): `/reset` non svuota tutte le tabelle (restano
`post_sentiment`, `post_toxicity`, `reported`, `sys_messages`, `agent_custom_features`, `image_posts`, le tabelle `memory_*` e
quelle di federazione; cancella invece `websites` e `interests`) e `/change_db` risponde 200 ma la sessione continua a
leggere il vecchio database.
Opzioni: A) replicare le due anomalie (stesso insieme di tabelle, stessa rotta che non cambia nulla); B) comportamento
conservativo: il reset svuota **tutte** le tabelle dell'esperimento (restano solo `emotions`, dato di riferimento che si
rigenera se manca, e il registro delle migrazioni) e il cambio di database cambia davvero: il nuovo database si apre e si
migra prima di sostituire motore e adattatore, e se qualcosa va storto non cambia nulla; C) come B ma anche con
un reset automatico all'avvio.
Scelta provvisoria: B (`YForum/YServer/database_service.py`), con una guardia in più: `ForumServerCore.reset_experiment`
rifiuta se ci sono client registrati (`force=True` la aggira; il riferimento accetta il reset in qualsiasi momento). Dopo un
reset l'orologio riparte dal primo slot; dopo un cambio riparte dall'ultimo round del nuovo database. Le migrazioni additive
girano all'avvio, al reset e al cambio. Deviazione dal riferimento, da confermare a G2; se preferisci A si tolgono due funzioni.

Esito G2 (2026-11-04): nessuna risposta della persona su questa voce; resta la scelta provvisoria B.


## Q-14 — `reset_db` e la sua conversione (F2)

Il riferimento legge `reset_db` dal file di configurazione del server come stringa (`"True"`/`"False"`); lo schema di YForum
lo tipizza booleano e `translate_config.py` converte la stringa.
Opzioni: A) booleano, default `false`; B) tenere la stringa come nel riferimento; C) booleano con default `true` (azzera a ogni avvio).
Scelta provvisoria: A. Un default che cancella i dati senza che nessuno lo chieda è rischioso; chi vuole l'azzeramento lo scrive.
Il server chiama `database.reset()` solo se la chiave è vera (Q-13).

Esito G2 (2026-11-04): scelta provvisoria accettata.


## Q-15 — Tipo degli identificatori e dei riferimenti (F2)

Con D-1 ogni chiave primaria è una stringa UUID (`VARCHAR(36)`). Scelte fatte nei modelli:
i riferimenti ai round (`post.round`, `reaction.round`, ...) sono UUID; le colonne di memoria che nel riferimento sono numeri di
round (`memory_*.round_id`, `last_accessed_round`, ...) restano `Integer` e contengono `rounds.seq`; il sentinella `-1` diventa la
stringa `'-1'` (`comment_to`, `shared_from`, `id_post`, ...); `recommendations.post_ids` resta testo con separatore `|`;
`emotions.icon` è testo; la conversione dei database del riferimento usa una mappa reversibile (UUIDv8 = etichetta della tabella +
vecchio intero, `YForum/legacy_ids.py`) che conserva l'ordine dei vecchi id.
Opzioni: A) quanto sopra; B) NULL al posto del sentinella; C) interi anche per i round delle tabelle di memoria con id UUID.
Scelta provvisoria: A (il sentinella testuale non cambia le query che confrontano con `-1` su SQLite; B le cambierebbe tutte).

Esito G2 (2026-11-04): scelta provvisoria accettata.


## Q-16 — Ambito di `seq` e chi lo assegna (F2)

`seq` è un intero monotono assegnato dal server sulle 14 tabelle in cui l'ordine conta (`models.SEQ_TABLES`), `NOT NULL` e unico,
senza default nel database. Lo assegna un listener `before_insert` (ORM) o `SequenceAllocator.next_block` (Core).
Rischio: uno scrittore fuori dal server (YWeb, uno script SQL) che inserisce senza `seq` ottiene un errore.
Opzioni: A) `NOT NULL` senza default (scelta attuale: l'errore è esplicito); B) default a livello di database (trigger o sequenza
PostgreSQL), diverso tra SQLite e PostgreSQL; C) `seq` nullable e ordine per `seq` poi per id.
Scelta provvisoria: A, in attesa di Q-17 (la scelta dipende da chi scrive davvero nel database).

Esito G2 (2026-11-04): scelta A confermata (`seq` NOT NULL, nessun default nel database).


## Q-17 — Compatibilità di YWeb con gli id UUID (F2, decisivo per G2)

`docs/parity/yweb_compat.md` (31 query di YWeb riscritte in Core, `tests/yweb_core.py`) e `docs/parity/yweb_queries.md`
(inventario di 913 istruzioni) dicono che cosa si rompe: 81 colonne dichiarate intere da YWeb sono stringhe in YForum (voce A-1),
nessuna colonna manca. Sono rotti: `int()` sugli id, il confronto con `-1` su PostgreSQL, gli ordinamenti per `id`/`max(id)`,
`Post.round >= giorno*24+ora`, gli inserimenti senza id, e la DDL di `reply_inbox_state` di YWeb. I numeri sono nella tabella del
rapporto G2. Il criterio no-go del piano ("una colonna letta da YWeb cambia tipo logico") è quindi verificato per costruzione.
Opzioni: A) accettare e cambiare YWeb in F12 (tipi stringa, `seq` per l'ordine, niente `int()`); B) aggiungere in YForum
default a livello di database (UUID e `seq` generati dal database) per gli inserimenti, lasciando i cambi di lettura a YWeb;
C) tornare a id interi per le tabelle lette da YWeb (rinuncia a D-1 per quelle tabelle); D) uno strato di viste compatibili.
Raccomandazione: A con B come ponte, ma la scelta è tua: cambia D-1 o il perimetro di F12. Non ho modificato YWeb.

Esito G2 (2026-11-04): scelta A, pura. Gli id restano UUID; YWeb si adatta in F12 (tipi stringa per gli id, `seq` per l'ordine, niente `int()`), come per YSimulator e le altre piattaforme HPC. Nessun default a livello di database in YForum. La lista dei punti da cambiare in YWeb è `docs/parity/yweb_adaptation_f12.md` (generata da `tools/gen_yweb_adaptation.py`). Il criterio "le query di YWeb riescono" di G2 è una deviazione nota e accettata, non un esito positivo.


## Q-18 — Colonne che YWeb dichiara e il riferimento non ha (F2)

Tre colonne esistono solo nei modelli di YWeb: `post.created_at`, `user_mgmt.activity_profile`, `user_mgmt.archetype` (YWeb le
aggiunge da sé con `sync_missing_model_columns`). Opzioni: A) non aggiungerle (scelta provvisoria, zero differenze di schema);
B) aggiungerle come colonne opzionali con una voce della lista. Scelta provvisoria: A.

Esito G2 (2026-11-04): scelta provvisoria accettata.


## Q-19 — Database di riferimento incompleti (F2, estende Q-6)

`dummy.db` risulta corrotto (rifiutato da SQLite), `small.db` è quasi vuoto e il commit di YServerReddit non è verificabile (Q-6).
I test di migrazione usano uno schema congelato popolato (`tests/refdb.py`), una copia di `small.db` e righe generate; `dummy.db`
è solo un caso di errore atteso. Opzioni: A) lasciare così; B) fornire un database reale di un esperimento completo.
Scelta provvisoria: A; con B i conteggi e l'idempotenza si verificano su dati veri (`YFORUM_REF_DBS`).

Esito G2 (2026-11-04): scelta provvisoria accettata.


## Q-20 — `rounds.seq` e il tempo (F2, lega Q-12)

`rounds` ha `seq` come le altre tabelle ordinate; `day` e `hour` restano. L'aritmetica dei round (differenze di round, finestre
"ultimi N round", `Post.round >= giorno*24+ora` di YWeb) deve usare `rounds.seq` (o giorno e ora), mai l'UUID. Se Q-12 sceglie
B (origine 0-based) l'offset si applica a `day`/`hour`, non a `seq`, che resta da 1. Nota per F3.

Esito G2 (2026-11-04): nessuna risposta separata; la parte sull'origine è risolta da Q-12 = B (`seq` da 1, giorno e ora da 0 nella tabella).


## Q-21 — Risultati su PostgreSQL (F2)

Girando su PostgreSQL 16 sono emersi due fatti: la chiave esterna di `agent_opinion.id_post` impediva il sentinella `'-1'`
(tolta, voce A-18) e la DDL di `reply_inbox_state` di YWeb (colonne intere con chiave esterna) fallisce interamente su UUID, quindi
l'`ensure_experiment_schema` di YWeb non finisce. Opzioni: A) lasciare così e correggere YWeb (Q-17); B) tenere la chiave
esterna con un'altra strategia per il sentinella (NULL). Scelta provvisoria: A.

Esito G2 (2026-11-04): scelta provvisoria accettata.


## Q-22 — "Ultimo arco" di una coppia: per `seq`, non per `round` (F3)

`/follow` e `/check_follow_relationship` del riferimento cercano l'ultimo arco di una coppia con `ORDER BY round DESC`
(a parità di round l'ordine non è definito). In YForum `follow.round` è un UUID (Q-15) e non si ordina per UUID (Q-2, Q-20).
Opzioni: A) ordinare per `seq` (ordine di inserimento: coincide con l'ordine per round finché i client consegnano i round in
ordine, cosa che la barriera garantisce); B) unire `rounds` e ordinare per `rounds.seq`, con ripiego su `seq` se il round non
esiste. Scelta provvisoria: A (nessun arco viene registrato in un round passato nel funzionamento normale); B resta possibile
se la persona vuole l'ordine per round anche per scrittori fuori dalla barriera.

## Q-23 — Memorizzazione invertita del follow e `/followers` (F3)

Il riferimento salva "A segue B" come `follow(user_id=A, follower_id=B)` e `/followers` di A elenca le righe con `user_id=A`, cioè
gli account che A segue, con `username` sempre quello di A (`docs/parity/reference-anomalies.md`). YWeb legge la tabella con la
stessa convenzione (`docs/parity/yweb_queries.md`), quindi invertire la memorizzazione renderebbe incoerenti i dati letti da YWeb.
Opzioni: A) replicare memorizzazione e risposta (scelta provvisoria: contratto dei dati e tracce d'oro identici, Q-4);
B) memorizzare nel verso naturale e adattare YWeb in F12; C) replicare la memorizzazione ma correggere solo `username` in
`/followers`. Raccomandazione: A in F3; la correzione di `username` (C) è una deviazione piccola da decidere a G3.

## Esito G3 (2026-11-04)

La persona ha chiesto di passare a F4 dopo il rapporto G3 senza contestare le voci aperte: registrato come via libera a G3.
Restano valide le scelte provvisorie: Q-22 = A (ordine dei follow per `seq`), Q-23 = A (follow invertiti e `username` di `/followers` replicati),
DV-1 e DV-2 (`docs/parity/deviations.md`) accettate. Qualunque obiezione si riapre in `deviations.md`.

## Q-24 — Utente "simile" di `similar_users_react` e `similar_users_posts` (F4)

La query del riferimento è un aggregato (`sum(...)`) senza `GROUP BY`: restituisce una riga sola, il cui `user.id` è quello della prima
riga scandita da SQLite, cioè il primo utente (id più basso) diverso dal richiedente, a prescindere dal profilo
(`docs/parity/recsys-tiebreak.md`). Opzioni: A) replicare (scelta provvisoria: le liste differenziali sono identiche, Q-4); B) calcolare
la somiglianza voluta dal codice (cambia le dinamiche rispetto al riferimento). Raccomandazione: A in F4; B come correzione di
comportamento da decidere insieme agli altri difetti del riferimento.

## Q-25 — Ordine degli hashtag di `/search` (F4)

Il riferimento legge `hashtags ... LIMIT 10` senza `ORDER BY`; SQLite risponde in ordine di id, cioè di creazione. Nel nuovo schema
`hashtags` non ha `seq` (non è nelle 14 tabelle di `SEQ_TABLES`). Opzioni: A) ricostruire l'ordine di primo uso (il `seq` più basso di
un post che porta l'hashtag; scelta provvisoria, nessun cambio di schema); B) aggiungere `seq` a `hashtags` (migrazione e conversione,
ordine esatto anche per due hashtag creati dallo stesso post). Con A due hashtag nati nello stesso post non hanno un ordine
determinato; il differenziale lo misura. Raccomandazione: A ora, B se il differenziale o la persona lo chiedono.

## Q-26 — Mention nascoste da shadow ban in `/read_mentions` (F4)

Il riferimento salta le mention di post nascosti da shadow ban (`_is_shadow_banned_post_hidden`, ganci della federazione). La
federazione non fa parte di F4. Opzioni: A) non implementare il salto finché non esiste lo shadow ban (scelta provvisoria: nessuna
differenza osservabile senza federazione); B) predisporre ora un ganci nel repository. Raccomandazione: A, e ripresa nella fase che
porta la federazione.

## Q-27 — Variante Redis dei recommender (F4)

YSimulator tiene in Redis una copia dei post recenti e fa rispondere da lì i suoi recommender (circa 3000 righe di
`recsys/*_redis.py` più `redis_repository.py`). In YForum la fonte di verità è un database solo. Opzioni: A) cache di lettura
attorno al repository SQL, con chiave = interrogazione + impronta delle tabelle lette (scelta provvisoria: stesse liste per
costruzione, spenta di default, `ServiceConfig(extra={"recsys_cache": client})` o `recsys_redis_url`); B) portare il modello
dati Redis di YSimulator (copia dei post recenti con scrittura a doppio canale). Limiti di A: le modifiche in loco del
`leaning` di un utente non cambiano l'impronta; i test girano con un client in memoria, e con un Redis vero solo se
`YF_REDIS_URL` risponde (qui non c'è: il test relativo è saltato). Raccomandazione: A in F4, B solo se serve davvero la
velocità di Redis a 100.000 agenti.

## Q-28 — Indici per i recommender a 10.000 utenti (F4)

Misura (differenziale a 10.000 utenti, mediana per richiesta `/read`, `docs/gates/G4-report.md`): senza indici YForum è più lento del
riferimento in 10 modi su 13 (da 1,2 a 2 volte, `common_user_interests` 146 contro 81 ms) perché il database è 8 volte più grande
(id UUID di 36 caratteri al posto di interi, D-1) e le interrogazioni del riferimento leggono le tabelle per intero. Con gli indici
di `PERFORMANCE_INDEXES` (`sql_recsys.py`: `post(reaction_count, seq)`, `post(user_id, seq)`, `post(thread_id)`, `reactions(post_id, type)`,
`reactions(user_id)`, `follow(user_id, follower_id)`, `follow(follower_id)`, `post_topics(post_id)`, `user_interest(user_id)`,
`user_interest(interest_id)`) tutti i 13 modi sono sotto la soglia di D-7 (mediana 4,3 ms contro 18,0 ms). Gli indici non fanno
parte dello schema approvato a G2 (`docs/parity/schema_allowlist.md`: il riferimento non ne ha). Opzioni: A) lasciarli spenti
(scelta provvisoria: nessun cambio di schema; il criterio dei tempi di G4 non è soddisfatto nella configurazione predefinita);
B) crearli all'avvio del server (`ServiceConfig(extra={"recsys_indexes": True})` acceso dalla configurazione del server) e
registrare A-16 in `schema_allowlist.md`; C) dichiararli nei modelli (stessa voce di allowlist, presenti anche nei database creati da
`create_all`). Raccomandazione: B o C, con A-16; la persona decide con DV-5.

**Esito (persona, 2026-11-04): opzione B.** Gli indici di `PERFORMANCE_INDEXES` si creano all'avvio del server e dopo `/change_db`
(`CREATE INDEX IF NOT EXISTS`, idempotente; `Services.ensure_recsys_indexes`) e sono accesi nella configurazione predefinita.
Si spengono per la diagnostica con `ServiceConfig(extra={"recsys_indexes": False})`, con la chiave `recsys_indexes` della
configurazione della simulazione o con `YFORUM_RECSYS_INDEXES=0`. Voce A-19 di `docs/parity/schema_allowlist.md`;
`scripts/schema_diff.py` la applica (regola A-19: indici non unici di `PERFORMANCE_INDEXES`, e confronta lo schema di un
database dopo l'avvio). Una tabella o colonna assente (database vuoto) si salta; un errore nella creazione si registra e non
ferma il server (le liste non dipendono dagli indici). DV-5 è chiusa quando le misure nella configurazione predefinita passano.

## Q-29 — Rotte portate in avanti da F7/F8 a F5 (F5)

L'agente rule-based del riferimento (`fake_base_agent.py`) usa rotte che `routes.csv` assegnava a F7 e F8: il post sceglie la sua comunità da
`/get_user_interests`, dopo ogni azione l'agente aggiorna i suoi interessi con `/set_user_interests`, la rete e il churn usano `/churn`, il voto
usa `/cast_preference`. Senza queste il ciclo completo di F5 (post con comunità, finestra di attenzione, churn) non gira.
Perimetro minimo portato in F5 (colonna `phase` di `routes.csv` ora F5): `/set_interests`, `/set_user_interests`, `/get_user_interests`,
`/get_post_topics`, `/get_post_topics_name`, `/get_topics`, `/churn`, `/cast_preference`; in più i metodi in batch `register_users` e `add_follows`
(registrazione della popolazione e `network.csv`, senza rotta nel riferimento). Restano in F7: `/get_sentiment` (l'agente rule-based non ne usa il
risultato: il testo è costante); in F8: opinioni, stress/reward, custom features. La finestra di `/get_user_interests` si misura in `rounds.seq` (Q-20).
Gli aggiornamenti di interesse che il client del riferimento fa con `/set_user_interests` dopo post, commento e reazione diventano l'azione
`SET_INTERESTS` (stesso effetto sulle righe di `user_interest`: una per argomento del post), accodata dopo l'azione che la causa.
I generatori di news (`share_link`), immagini (`share_image`) e voto (`cast`) sono scritti ma restano inerti finché non esistono i pezzi lato
server di F8/F10 (`cast` ha già il processore `CAST`; `SHARE_LINK` e `SHARE_IMAGE` non hanno processore e il router li rifiuta).
Esito: provvisoria, approvata da Giulio il 2026-11-05 via "procedi con F5".

## Q-30 — Generatori di azione scritti sulla forma di YSimulator, non copiati; `apply_actions`; azioni inerti (F5)

I generatori di azione (`BaseGenerator`, `ActionGeneratorFactory` e uno per azione) seguono la forma di YSimulator (un generatore per azione,
una fabbrica, scelta pesata con `actions_likelihood`) ma sono **riscritti** per il dominio forum e per gli id stringa (D-1): il comportamento è quello
di `fake_base_agent.py` del riferimento, non quello di YSimulator, quindi non c'è file copiato e non c'è riga di provenienza (`docs/provenance.md`
registra solo `content_store.py` e i dati copiati). Il rollback "per generatore" di F5 si fa togliendo l'azione da `actions_likelihood` o il generatore dalla fabbrica.

- `apply_actions(client_id, actions)` (server): applica azioni nel contesto del round corrente senza segnare il client come "consegnato". Serve agli
  effetti che il client ordina fra una consegna e l'altra (follow giornaliero, nuovi agenti, risposte alle menzioni); `submit_actions` resta l'unica
  che chiude il round del client (barriera).
- Azioni inerti: `share_link`, `share_image`, `image`, `share` non producono nulla e non consumano numeri casuali; `share` è attiva solo con
  `simulation.share_enabled` (nel riferimento `select_action` la filtra se `federation.share_allowed()` è falso). `news` è mappata su `share_link`.
- Archetipi: nessuno (il riferimento rule-based non li usa); l'aggancio resta spento per default.
- Seguire: l'agente rule-based del riferimento non segue mai (anomalia già nota: probabilità 0 sotto `YClientBase`). YForum lo riproduce nella
  mini-campagna con `probability_of_daily_follow = 0`; `follow` e `follow_back` sono provati dai test portati e da un'esecuzione separata non baseline
  (`scripts/f5_run.py --daily-follow 0.1 --follow-back`: 347 righe di follow). Non è una deviazione: coincide col comportamento osservabile del riferimento.
- Dopo un riavvio gli id che il server genera (turni, utenti nuovi) cambiano: il contenuto del database è uguale a meno di quegli id. La riproducibilità
  esatta vale per due esecuzioni complete con lo stesso seed e un client (verificata sia in-process sia su Ray).
- Con più client la crescita e il churn si calcolano per client (percentuali sui suoi agenti attivi): a 1.000 agenti x 7 giorni gli utenti registrati sono 1.223, 1.163 e 1.095 a 1, 2 e 4 client.
Esito: proposta, da rivedere insieme a G5.

Verifica per precedente YSimulator, per istruzione della persona 2026-11-05 («sciogli i punti sollevati usando YSimulator come reference implementation»):
- Forma del framework: **risolta per precedente YSimulator** (ref: `YSimulator/YSimulator/YClient/action_generators/factory.py:16-79`: fabbrica con registro azione -> classe, `register_generator`, nomi dell'azione in minuscolo; `base_generator.py`). YForum ha già la stessa forma (`generators/factory.py`: `register_generator`, `get_generator`, `has_generator`, `list_actions`). Nessuna modifica.
- Archetipi: **risolta per precedente YSimulator** (ref: `YSimulator/YSimulator/YClient/client.py:241-244`: `simulation.agent_archetypes.{enabled (default False), distribution, agent_downcast}`). Aggiunta la stessa chiave allo schema del client (`simulation.agent_archetypes`, spenta per default); con `enabled: true` il simulatore rifiuta la configurazione (il riferimento del forum non ha archetipi e il campionamento non è portato). Test in `tests/test_client_simulator.py`.
- Azioni inerti (`share_link`, `share_image`, `image`, `share`): **precedente NON chiaro**. In YSimulator quei generatori esistono e producono azioni reali (`factory.py:50-66`), ma in YForum il server non ha ancora i processori `SHARE_LINK` e `SHARE_IMAGE` (F8/F10). Resta la scelta provvisoria (generatori inerti che non consumano numeri casuali), da confermare dalla persona.

## Q-31 — La riga `Admin` del database pulito del riferimento (F5)

Il database pulito del riferimento contiene già un utente `Admin` (id 1). Il suo strumento di metriche (`tools/run_baseline.py`, F0) filtra
`username != 'admin'` ma, con SQLite che distingue le maiuscole, la riga viene contata: `users_registered` e gli `n` delle distribuzioni per utente della
baseline contano 100 + nuovi + 1. YForum non crea quella riga all'avvio (il server crea solo lo schema; l'adattatore delle tracce d'oro la inserisce, `golden_replay.md`).
La mini-campagna di G5 confronta YForum con il riferimento **senza** quella riga (si modifica una copia del database del riferimento, non lo strumento),
perché è ciò che la baseline voleva misurare; con la riga contata `users_registered` e quattro `n` risultano 1 sotto il riferimento (differenza di
un utente fissa, non statistica, nei 20 seed). Non cambia le dinamiche (Admin non agisce).
Domanda per la persona: il database pulito di YForum deve contenere la riga `Admin` come quello del riferimento (utile se YWeb la presuppone, F12)?
Finché non si decide, non è registrata come deviazione: non altera il comportamento della simulazione.
Verifica per precedente YSimulator (2026-11-05): **risolta per precedente YSimulator** (ref: `grep -rn -i admin YSimulator/YSimulator/YServer` non trova nulla: il server di YSimulator non crea nessun utente `Admin` nel database pulito né nei caricatori). YForum, che non crea la riga, segue il precedente: non si aggiunge la riga né una nota di schema, e il confronto della mini-campagna continua a leggere il riferimento senza la sua riga `Admin` (è ciò che il filtro `'admin'` della baseline voleva misurare). Resta da dire alla persona che YWeb (F12) potrebbe presupporre la riga: se così fosse, la si aggiunge allora.
Esito: chiusa per precedente.

## Q-32 — Lettura del criterio della mini-campagna: 3 o 20 seed (F5)

`thresholds.md` definisce σ_rif sui 20 seed e rimanda a F13 la ripetizione della baseline a 20 seed; il piano di F5 parla di una "mini-campagna" a 3 seed. G5 è stato valutato a 20 seed per stack (riferimento rieseguito, seed 1-3 identici alla baseline) e il confronto letterale a 3 seed è riportato come informativo (8 metriche su 47 oltre 1 sigma, rumore di σ_rif da 3 valori).
Verifica per precedente YSimulator/YDating: **precedente NON chiaro**. YSimulator non ha un criterio di equivalenza con σ del riferimento; YDating usa «3 seed per configurazione, media e intervallo» (`YDating/docs/validation-targets.md:5`) per le proprie regolarità, non per un confronto con un riferimento. Resta la lettura a 20 seed; **da confermare dalla persona**. Se la persona vuole la lettura letterale a 3 seed, G5 non risulta superato (criterio (a) non soddisfatto).
Esito: provvisoria.

## Q-33 — Moduli del servizio LLM copiati da YSimulator e pacchetto dei prompt unito (F6)

`LLM_interactions/{llm_service,vllm_service,remote_batch_service}.py` e `llm_utils/*` (bilanciatore di carico, tentativi, costi, parser delle risposte, GPU)
sono copiati da YSimulator con provenienza (solo i percorsi di import cambiano, più la formattazione di black). I due servizi leggono all'importazione
chiavi `llm_service__*` / `vllm_service__*` del pacchetto di YSimulator: `prompts_internal.json` (e la versione `.it`) di YForum è quindi il pacchetto del
riferimento (tutte le sue chiavi invariate, ancorate al golden dei 200 contesti) **più** quelle 34 chiavi di YSimulator, senza collisioni (verificato). I
metodi `generate_*` di quei servizi portano i prompt di YSimulator, non quelli del forum: i generatori LLM di YForum (F6) costruiscono i prompt del riferimento
(`base_agent.py`) e **non** usano il servizio: in F6 le chiamate al modello sono dirette (`YForum/YClient/llm/direct.py`, trasporto OpenAI-compatibile/Ollama del riferimento, Q-34). I moduli copiati (servizio Ray, vLLM, batch remoto, bilanciatore, tentativi, costi) sono nell'albero con la provenienza ma non sono collegati al client: limite dichiarato (Q-37). Esito: approvata dalla persona il 2026-11-05 ("procedi" dopo il rapporto di G6).

## Q-34 — Chiamate dirette al posto di autogen e struttura dell'agente LLM (F6)

Il riferimento fa ogni chiamata come una conversazione a due di autogen (`AssistantAgent` + `initiate_chat`, un turno). YForum la sostituisce con una chiamata diretta che produce la stessa sequenza di messaggi (sistema dell'agente che risponde, messaggio dell'utente, una seconda chiamata se l'handler ha risposte automatiche), con il trasporto del riferimento (`autogen_compat`: OpenAI-compatibile/Ollama). I metodi di `Agent` che decidono e scrivono sono **estratti alla lettera** dal riferimento (`tools/extract_llm_agent.py` → `llm_agent/reference_methods.py`, 103 metodi); cambiano solo gli id (`_pid`: UUID invece di interi, D-1), la sentinella delle radici e le chiamate HTTP, che passano da una shim (`http_shim.py`): le letture vanno alla rotta omonima del server, le scritture diventano `ActionDTO` del lotto. Il risultato di ogni metodo è confrontato con il riferimento dai test portati e dal golden degli hash dei prompt. Esito: approvata dalla persona il 2026-11-05 ("procedi" dopo il rapporto di G6).

## Q-35 — Cosa non c'è in F6: memoria, affetto proattivo, stress/ricompensa, opinioni, registro delle decisioni (F6)

Il piano di F6 non nomina questi sottosistemi del riferimento (la memoria è `y_memory_subsystem`, F7 porta il sentiment e le opinioni). Gli interruttori sono spenti e la configurazione rifiuta di accenderli (`ValueError`), i ganci dei metodi copiati sono vuoti. Il riferimento ha la memoria accesa di default; nella baseline la rotta `/memory/get_context` risponde 500 (`reference-anomalies.md`), quindi nel confronto del pilota la differenza riguarda il richiamo di discussioni precedenti. Deviazione DV-6, approvata il 2026-11-05. Esito: approvata dalla persona il 2026-11-05 ("procedi" dopo il rapporto di G6).

## Q-36 — Stub deterministico del modello e dei pilota (F6)

Lo stub di YForum (`llm/stub.py`) classifica il prompt con regole e risponde con un hash di sha256 del prompt: stessa serie di richieste, stesse risposte. Risponde anche alla scelta del bersaglio nel thread e all'annotazione delle emozioni; lo stub del riferimento (`tools/stub_llm_server.py`) risponde "NONE" alla scelta del bersaglio e non è stato toccato (le baseline ne dipendono). Un pilota fatto con gli stub serve a provare che la corsa termina; la lettura alla cieca richiede un modello reale (`docs/pilot.md`). Esito: approvata dalla persona il 2026-11-05 ("procedi" dopo il rapporto di G6).

## Q-37 — Servizio LLM di YSimulator copiato ma non collegato; chiamate sequenziali (F6)

La specifica di F6 elenca un bilanciatore di carico, i tentativi e il conteggio dei costi. I moduli copiati da YSimulator (Q-33) li contengono, ma il client di F6 chiama il modello in sequenza, un agente alla volta, come il riferimento; collegarli richiede un lavoro a lotti per slot (le chiamate di un round sono indipendenti solo fra agenti diversi) che altera l'ordine dei numeri casuali e quindi la riproducibilità dei seed. Non è fatto in F6: la persona decide se è lavoro per F13 (prestazioni). Esito: rinviata a F13 (la persona, 2026-11-05, "procedi": il collegamento del servizio e il lavoro a lotti per slot si valutano con le prestazioni).

## Gate G6: go della persona (F6)

G6: go dato dalla persona il 2026-11-05 con "procedi"; l'esito della lettura alla cieca non è stato comunicato nel messaggio. Interpretazione di "procedi" (coordinatore): si accettano le proposte del rapporto di G6, cioè DV-6 e DV-7 approvate come deviazioni, Q-33..Q-36 approvate, Q-37 rinviata a F13. Nel rapporto `docs/gates/G6-report.md` il campo del conteggio delle chiamate al modello del riferimento con un modello reale era 0: il contatore è quello dello stub (`/stats`), che con `--llm-url` non vede nulla. Ora il valore è "non contato" e il rapporto lo dichiara; nessuna cifra di chiamate con un modello reale è riportata.

## Q-38 — Servizio di annotazione: pool di thread, non attori Ray (F7)

La specifica chiede un pool di attori con coda limitata. Il sentiment VADER è calcolato dentro la richiesta (i commenti e `/get_sentiment` lo leggono subito); la tossicità va a un pool di thread con coda limitata (`annotation/pool.py`), con un solo scorer Detoxify caricato in modo pigro e condiviso. Le righe sono scritte nell'ordine di sottomissione da `drain()`, chiamato alla fine di `apply_actions` e `submit_actions` prima che il client sia contato al barrier: il database è deterministico e il barrier attende le annotazioni del round. Con `annotation_workers=0` è sincrono come il riferimento. Un attore Ray per modello darebbe lo stesso effetto con più cerimonia; si può aggiungere se a 1.000.000 di agenti la tossicità diventa il collo di bottiglia (F13). Deviazione DV-8, in attesa della persona.

## Q-39 — Cosa ha trovato F7 (F7)

- Il sentiment di F3 (`default_sentiment`) usava il pacchetto `vaderSentiment`, che dà punteggi diversi da `nltk.sentiment.SentimentIntensityAnalyzer` del riferimento. Ora `textual_data.vader_sentiment` usa nltk; il lessico, se manca, è ricavato da quello di `vaderSentiment` (assunzione: stesso file; `annotation_parity` dichiara da dove viene). Il differenziale prova l'uguaglianza delle righe scritte.
- La scelta del tema è divisa come nel riferimento: `topic_sampling.py` (numpy, copia identica) per l'agente LLM, `topic_sampling_random.py` per quello a regole; il seme numpy globale è fissato a ogni passo.
- I test `test_toxicity_runtime`, `test_hashtag_normalization`, `test_one_topic_per_post`, `test_weighted_topic_selection`, `test_image_annotation_regressions` non esistono con quei nomi nel riferimento: sono scritti nuovi sulle stesse funzioni copiate (il test delle immagini ha un caso saltato fino a F10).
- Le opzioni `sentiment_annotation`, `toxicity_annotation`, `emotion_annotation`, `annotation_workers`, `annotation_queue` sono nello schema di configurazione e nella traduzione; prima non arrivavano all'attore del server (corretto in `run_server.py`).
- Esito: approvata dalla persona il 2026-11-05 ("approvati", insieme a DV-8). Q-38 non è nominata in quell'approvazione: resta come registrata.

## F8 avviata con G7 aperto (F8)

F8 avviata su istruzione della persona (2026-11-05, "parti con G8") con G7 ancora aperto (toxicity_model non eseguito; DV-8 e Q-39 ancora in attesa di approvazione: NON considerarle approvate). G7 resta "aperto" in `docs/phases.md` e in `docs/gates/G7-report.md`; i criteri di G7 non sono toccati.

## Q-40 — Definizione di "3 valori per evento" e nomi di OpinionHandler/OpinionManager (F8)

- Domanda: il piano chiede che la sensibilità dei risultati ai "3 valori per evento" sia uguale al riferimento entro una soglia, ma non definisce né i tre valori né la soglia.
- Lettura più letterale usata (nessuna soglia tocca quelle del piano): per ogni evento della tabella `StressRewardSystem.DEFAULT_CONFIG["events"]` (famiglia.sottotipo, 12 eventi) i due valori base (stress, reward) sono scalati a tre livelli (x0,5, x1, x2) e, per ciascuno, i delta calcolati su una griglia di 4 x 4 x 3 x 3 stati (stress, reward, tratti, relazione) sono confrontati tra riferimento e YForum. Soglia: uguaglianza entro 1e-12 (assoluta) dei delta e dell'ampiezza dei tre risultati; i due codici sono identici per hash AST, quindi la soglia non è stretta per caso. Eseguito da `tests/test_stress_opinion_parity.py::test_sensitivity_to_the_three_values_per_event_is_the_reference_one`.
- Alternativa non scelta: leggere "3 valori" come i tre campi di un evento di annotazione (tono, direttezza, forza del sostegno). Se la persona intendeva questo, va aggiunto un secondo confronto; il test di griglia dei delta già varia direttezza e sostegno.
- Nomi: nel riferimento della foresta non esistono classi `OpinionHandler` e `OpinionManager` (la logica è nell'agente di YClientReddit e nelle rotte di YServerReddit); i nomi sono quelli di YSimulator e restano come classi sottili (`YServer/opinion_dynamics/opinion_handler.py`, provenienza in `docs/provenance.md`). Le rotte sono il contratto verificato.
- Esito: registrata; da confermare con la persona.

## Cosa ha trovato F8 (F8)

- Il test `y_web/tests/test_forum_opinion_topic_fallback.py` legge il sorgente del riferimento con stringhe che il commit fissato (efc237a) non ha più (la risalita alla radice del thread è in `_resolve_thread_root_id`, stesso comportamento); il porting usa le stringhe del commit fissato e verifica il comportamento su YForum. Il secondo test dell'originale richiede un database di esperimento locale (non nel repository): il suo scenario è ricostruito.
- Divergenze reali emerse dal replay delle tracce d'oro e dichiarate: DV-9, DV-10, DV-11 (tutte "in attesa della persona").

## Riferimenti congelati: controllo esplicito (F8)

Un controllo di provenienza fallito sul Mac della persona (G7, "Provenienza ... e indipendenza") non era diagnosticabile dal rapporto. Cause candidate, in ordine: (1) i checkout di riferimento della persona (in particolare YServerReddit, da cui vengono `hashtag_text.py`, `textual_data.py` e due righe di `content_management.py`, file che cambiano spesso) non sono ai commit congelati D-2 e l'hash di origine differisce; (2) file di riferimento con modifiche non committate; (3) un file copiato di YForum modificato dopo la riga di provenienza; (4) file `.py` non tracciati nell'albero (scansionati da provenienza e indipendenza); (5) un pacchetto `y_client`/`y_web` installato o in `PYTHONPATH` nell'ambiente. Non riproducibile qui (esito pulito a d06bd58, a HEAD e con albero sporco). Cambiato: i commit congelati sono in `docs/parity/frozen_references.json`; `scripts/frozen_refs.py`, il preflight dei gate (fallisce se un riferimento presente non è al commit congelato o è modificato; `YF_ALLOW_REF_MISMATCH=1` lo riduce ad avviso) e `tests/test_provenance.py::test_reference_checkouts_are_at_the_frozen_commits` (un solo errore chiaro con atteso/trovato; i confronti di hash di quel repository sono saltati con la ragione); il dettaglio dei fallimenti dei rapporti elenca i test falliti per nome e le righe di asserzione; `scripts/diagnose_env.sh` stampa tutto in un colpo.

## Approvazione di DV-8 e Q-39 (F8)

Il 2026-11-05 la persona ha approvato DV-8 e Q-39 ("approvati"). G7 resta "aperto" finché `toxicity_model` non è eseguito (detoxify e torch assenti sul portatile): il rapporto committato `docs/gates/G7-report.md` non cambia da qui; sarà rigenerato dall'esecuzione sul Mac della persona (con detoxify, torch, nltk, vaderSentiment). `scripts/gate_g7.sh` legge lo stato dalle righe di `docs/parity/deviations.md`: con DV-8 approvata non ci sono più deviazioni di F7 in attesa, quindi G7 può risultare "superato" se `annotation_parity` esegue `toxicity_model` con 0 differenze e i test portati passano. DV-9, DV-10, DV-11 e Q-40 (F8) restano in attesa della persona.

## F9 avviata con G7 e G8 ancora aperti (F9)

F9 avviata su istruzione della persona (2026-11-05, "passa a F9") con G7 e G8 ancora aperti. G7 resta "aperto" fino all'esecuzione di `toxicity_model` sul Mac della persona (DV-8 e Q-39 sono approvate); G8 resta "aperto": DV-9, DV-10, DV-11 e Q-40 sono ancora in attesa della persona e NON sono da considerare approvate. I criteri di G7 e G8 non sono toccati.

## Esito di F9 (F9)

G9 è "aperto" (controlli automatici tutti PASS, `docs/gates/G9-report.md`): il recall italiano/inglese con il modello reale (Ollama + `embeddinggemma`) non è eseguito qui (SALTATO) e DV-12, DV-13 e DV-14 attendono la persona. Come per F7 e F8, F9 resta "in corso" in `docs/phases.md` finché il gate non è "superato". Il comando per la persona è nel rapporto.

## F10 avviata con G7, G8 e G9 ancora aperti (F10)

F10 avviata su istruzione della persona (2026-11-05, "prosegui con la fase successiva") con G7, G8 e G9 ancora aperti. Nessuna deviazione in attesa è da considerare approvata.

## F10 avviata con G7, G8 e G9 ancora aperti (F10)

F10 avviata su istruzione della persona (2026-11-05) con G7, G8 e G9 ancora aperti. I loro criteri non sono toccati; DV-9..DV-14, Q-40, `toxicity_model` di G7 e la prova con gli embedding reali di G9 restano in attesa della persona e NON sono da considerare approvati.

## Esito di F10 (F10)

Le fixture dei feed in `tests/fixtures/feeds` sono costruite a mano sulle forme che il lettore del riferimento incontra (RSS con `media:content`, Atom, listing JSON di Reddit, pagina con metadati Open Graph): non sono registrate da siti reali (README della cartella). DV-15, DV-16 e DV-17 attendono la persona; la colonna `websites.fetch_images_*` dello schema pulito (allowlist A-6) è nell'allowlist approvata (A-6). F10 resta "in corso" in `docs/phases.md` finché G10 non è "superato".

## F11 avviata con G7-G10 ancora aperti (F11)

F11 avviata su istruzione della persona (2026-11-05, "passa a F11") con G7, G8, G9 e G10 ancora aperti. DV-9..DV-17 e Q-40 NON sono approvate e non vanno trattate come tali; i criteri dei gate precedenti non sono toccati. Il rapporto di G7 è stato rigenerato dal gate (`scripts/run_gate_tests.sh G7`): "aperto", controlli automatici PASS; la versione "non superato" con FAIL entrata in `[YF-F9.2]` era un rapporto fallito rigenerato per errore.

## Esito di F11 (F11)

Federazione lato server (adattatore, SafeGate, tabelle, visibilità, cross-post con piattaforma e nome, citazione con riferimento all'autore, migrazione dei topic, link "shared from"), lato client (`YClient/federation.py`) e gateway umano (`YGateway`: HTTP su loopback con token, modalità offline) sono in `[YF-F11.1]`-`[YF-F11.n]`. La federazione e la partecipazione umana sono spente per configurazione (INV-01): spente, YForum è un forum singolo. L'SDK `ysocial_federation` resta opzionale; senza di esso i test di federazione si saltano. G11 è il gate della persona: lo script valuta i criteri automatici e dice "in attesa della persona", mai "superato". DV-18..DV-21 e le domande di `docs/gates/G11-security-review.md` (autenticazione solo con token, limite di frequenza offline per processo, metodi `human_*` sull'attore Ray, `human.enabled` spento di default) attendono la persona; DV-9..DV-17 e Q-40 restano in attesa e NON sono approvate. La corsa di World Simulation (forum + YSimulator, 100 agenti, 3 giorni) è `scripts/federation_world_run.py`: dura circa 25 s, quindi non ha segmenti; una corsa interrotta non si riprende (un membro fermato a metà giornata riprenderebbe da un tick già superato dal coordinatore e un membro finito non può rifare hello).

## F12 avviata; schema del server e metadati di YWeb (F12)

F12 avviata su istruzione della persona (2026-11-06, "riprendi l'implementazione") con G7-G11 ancora aperti; D-5 è approvata (opzione A). Il lavoro in YSocial va nel branch `implementation-YForum`, creato da `origin/federation`.

Domanda aperta Q-F12-1 (non decisa dall'agente). YWeb scrive nel `server_config.json` di ogni esperimento HPC alcune chiavi di metadati che le sue pagine leggono (`platform_type`, `database_uri`, `data_path`, `is_remote`, `opinion_dynamics_enabled`, `stress_reward_enabled`, `experiment_configuration_confirmed`; `experiment_name` e le chiavi `*_annotation` sono già nello schema). `schemas/config/server_config.schema.json` di YForum rifiuta le prime sette con "unknown key (not in the schema)", quindi un esperimento creato da YWeb non partirebbe. Opzioni: A) aggiungere quelle chiavi allo schema come proprietà opzionali senza effetto sul runtime, come fa lo schema di YDating (raccomandata: modifica piccola, nessun cambiamento di comportamento, nessun intervento sulle pagine di YWeb degli altri backend); B) tenere i metadati in un file separato scritto da YWeb e adattare le pagine di YWeb che leggono quelle chiavi (rischio di toccare il comportamento degli altri backend, che G12 vieta). Finché la persona non sceglie, la generazione della configurazione in YSocial non è collegata alla creazione dell'esperimento e lo schema di YForum non è modificato.

## Q-F12-1 — esito (F12)

La persona ha scelto l'opzione A (2026-11-06) con un requisito: gli interruttori di `/admin/experiment_details/` (annotazioni, memoria, opinioni, stress/reward) devono funzionare per il forum HPC come per gli altri esperimenti, cioè attivare davvero i moduli. Lo schema del server accetta quindi i metadati di YSocial e gli specchi degli interruttori (opzionali, senza default, ignorati dal runtime) e YSocial scrive anche le chiavi che il runtime legge davvero: `*_annotation` e `stress_reward.enabled` nel server; `simulation.emotion_annotation`, `simulation.opinion_dynamics.enabled`, `stress_reward.enabled` e `agents.memory_enabled` nel client. Nessun cambiamento di comportamento del runtime; le chiavi sono elencate come nuove in `docs/parity/config-translation.md`.

## Chiusura del progetto (2026-11-07)

La persona ha dichiarato YForum completato. Registrato: le deviazioni in attesa (DV-1, DV-2, DV-9 e seguenti) sono
accettate con la chiusura; G12 e G13 non sono stati eseguiti (vedi `phases.md`, "Chiusura del progetto"). Nessuna
decisione tecnica cambia: i comportamenti e le impostazioni descritti sopra restano quelli in vigore.
