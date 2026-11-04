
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

Come nel riferimento (YSimulator) e in YDating, `get_instruction` toglie i client senza heartbeat ma non
ricontrolla la barriera: se il client scaduto era l'unico a non aver consegnato, gli altri aspettano finché
qualcuno consegna o completa di nuovo. In F1 il comportamento è copiato così com'è (nessun test lo richiede).
Opzioni: A) lasciarlo; B) chiamare `_check_barrier_and_advance()` dopo la rimozione di un client scaduto.
Raccomandazione: B, in una fase con un test che lo dimostri (F3), dichiarandolo come deviazione dal riferimento.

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
