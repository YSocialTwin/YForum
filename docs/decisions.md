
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
