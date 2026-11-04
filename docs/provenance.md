# Provenienza del codice copiato

Ogni file copiato da un altro repository YSocial compare in questa tabella con repository e percorso di
origine, commit congelato, sha256 del file di origine e le modifiche fatte (decisione D-3: copia con
provenienza, nessuna dipendenza a runtime).

Regole (vedi `tests/test_provenance.py`):

- Un file **identico** all'origine (colonna *Copia identica* = sì) non ha intestazione e il suo sha256 deve restare
  quello indicato. Se deve divergere si apre prima una voce in `docs/decisions.md`.
- Un file **adattato** inizia con `# Provenance:` e `# Changes:` ed elenca le modifiche nella colonna *Modifiche*.
- Se il checkout di riferimento è presente (cartella accanto a YForum, oppure `YFORUM_REF_ROOT`), il test confronta
  anche lo sha256 di origine con il file vero; altrimenti quel caso è saltato con il motivo.
- I commit sono quelli congelati in F0 e indicati dalla persona: YSimulator `2fc1721`, YDating `7279981`.
  I checkout di riferimento usati per copiare non contengono la cartella `.git`, quindi il commit non è
  verificabile da lì; il fatto verificabile è lo sha256 (vedi `docs/decisions.md`, Q-6).

| File | Origine | Percorso origine | Commit | sha256 origine | Copia identica | Modifiche |
| --- | --- | --- | --- | --- | --- | --- |
| `YForum/prompt_store.py` | YSimulator | `YSimulator/prompt_store.py` | `2fc1721` | `9ed426ea936fbd060ee6acd2b20b281f9a3d84b35be5936bc8b6fcfe5120f03f` | sì | nessuna |
| `YForum/protocol_tokens.py` | YSimulator | `YSimulator/protocol_tokens.py` | `2fc1721` | `5fe9dee98d79d6e18c549e9c1547ec78cf72d5053c41974213d5246c41007725` | sì | nessuna |
| `YForum/common_utils.py` | YSimulator | `YSimulator/common_utils.py` | `2fc1721` | `8dc4122f47035eaef3d39e75cb9ff17420ea452c87fa8b93b37f5b13797aeac0` | no | nome YForum nel docstring; F2: gli schemi sono `<nome>.schema.json` e una chiave sconosciuta è segnalata col percorso della chiave stessa (non del genitore) |
| `YForum/ray_utils.py` | YDating | `YDating/ray_utils.py` | `7279981` | `fbe540fac1003512d68a515809715615ed878c73e201098755a67d481e1cfda0` | sì | nessuna |
| `YForum/YServer/coordination/__init__.py` | YSimulator | `YSimulator/YServer/coordination/__init__.py` | `2fc1721` | `1fe37448166bcd285fb51371439b7898818a03e0869e3fb1fa7c52ccf9e13b5d` | no | percorso di import e nome nel docstring YSimulator -> YForum; nessun cambiamento funzionale |
| `YForum/YServer/coordination/archetype_manager.py` | YSimulator | `YSimulator/YServer/coordination/archetype_manager.py` | `2fc1721` | `1524288c98d04be05c290364dd7f8a7d1b9c9739e296e8d94ab328d8eb472bc8` | no | percorso di import YSimulator -> YForum; nessun cambiamento funzionale |
| `YForum/YServer/coordination/barrier_handler.py` | YSimulator | `YSimulator/YServer/coordination/barrier_handler.py` | `2fc1721` | `c3e18f85e08af407b67a2c7b273378f3e9798acc693e3bc16ba73ae782feccd2` | no | percorso di import YSimulator -> YForum; nessun cambiamento funzionale |
| `YForum/YServer/coordination/client_manager.py` | YSimulator | `YSimulator/YServer/coordination/client_manager.py` | `2fc1721` | `72099bd5244e56150fa19373c6c8d1bc3fc6d7c1f5fe87cd539c21d6c5c1ed8a` | no | percorso di import YSimulator -> YForum; nessun cambiamento funzionale |
| `YForum/YServer/coordination/round_manager.py` | YSimulator | `YSimulator/YServer/coordination/round_manager.py` | `2fc1721` | `a6950b93251b38756cf50ed61b0d02f636c295df3d22fe12eabd1ad0ff29932b` | no | percorso di import YSimulator -> YForum; nessun cambiamento funzionale |
| `YForum/utils/init_db.py` | YSimulator | `YSimulator/utils/init_db.py` | `2fc1721` | `87b64c9df465cc7893a1aabfb4b1e9caf42e025c6004634d7742a44a796b1bf3` | no | percorso di import dei modelli; migrazione di moderazione e MySQL rimossi; SQLite aperto in modalità WAL; nomi predefiniti yforum.db e yforum (stesso adattamento di YDating); `database_url()` separata da `create_database_engine`; `initialize_database` esegue `apply_migrations` (tabelle, colonne additive, dati iniziali) invece di `create_all` |
| `YForum/ids.py` | YDating | `YDating/ids.py` | `7279981` | `397dcabccf6860f29b47ce51f1077fca879c1aa1990f718b70291110c56eb4b0` | no | namespace yforum; `agent_id_for` rimosso (arriva con la popolazione, F5); docstring |
| `YForum/YServer/database_adapter.py` | YDating | `YDating/YServer/database_adapter.py` | `7279981` | `38f31f48c572a7ec2efab78ed5a98a15d1bd0be55d69a7fea5bbca4f736ecfa9` | no | import YDating -> YForum; gli hook sugli utenti non restituiscono nulla (il forum non ha archetipi: la tabella utenti del riferimento non ha la colonna); client Redis opzionale e funzioni delle chiavi come in YSimulator (nessuna scrittura differita: i dati del forum stanno in SQL); `rebind()` per il cambio di database; docstring |
| `YForum/YServer/classes/schema_migrations.py` | YDating | `YDating/YServer/classes/schema_migrations.py` | `7279981` | `49080744d0fc75fc7d1cbd7438e8210d816f7b86e50095c1a7b8774f475d8fa0` | no | registro a tre versioni (rounds, modello dati del forum, colonne additive del riferimento); colonne e indici additivi del riferimento (`ensure_moderation_schema`, `_ensure_image_post_schema`, `_ensure_comment_dedupe_schema`, `_ensure_memory_schema_evolution` di YServerReddit, che non è un repository git: nessun commit) riscritti come funzioni idempotenti sui modelli YForum; passaggio di `rounds` di F1 a `seq`; dati iniziali delle emozioni; import YDating -> YForum; docstring |
| `YForum/config_validation.py` | YDating | `YDating/config_validation.py` | `7279981` | `5461df754a427108b9677dd96e6b0e9c779f9139fd83bc4e32f790d56998f26e` | no | nome YForum nel docstring; F2: gli schemi sono `<nome>.schema.json` e una chiave sconosciuta è segnalata col percorso della chiave stessa (non del genitore) |
| `YForum/cli/validate.py` | YDating | `YDating/cli/validate.py` | `7279981` | `aafe2570a572fef8ec4f3ad19b206cf542ff5105ff7a8692ee39fbaa89b17036` | no | controlli su popolazione, prompt e recommender rimossi (arrivano con F5, F6, F4); aggiunto il controllo di coerenza di num_slots_per_day; nomi YDating -> YForum |
| `YForum/YServer/logging_utils.py` | YDating | `YDating/YServer/logging_utils.py` | `7279981` | `1d444902717598b0c3ba75660bd41f9d4f8c8c34810fee2146e28ec630019416` | no | il docstring non cita l'identificatore di requisito FR-D-22; nessun cambiamento funzionale |
| `YForum/YClient/classes/ray_models.py` | YDating | `YDating/YClient/classes/ray_models.py` | `7279981` | `d608ee77fb724932f6c1b1b9f36015b34adf9f7bbf6f5f8dd7c2fb494a1f5601` | no | restano solo l'istruzione di clock e l'azione generica; id come stringhe (D-1); le azioni tipizzate del forum arrivano con F3; docstring |
| `YForum/YServer/server.py` | YDating | `YDating/YServer/server.py` | `7279981` | `ac3ceecc5a48d2e98ca7796189c62a751243165a54c5cb32a8f94dc80c540907` | no | solo il ciclo vuoto (client, clock, barriera, heartbeat, log delle richieste); niente servizi di dominio, router delle azioni, umani, memoria, federazione; protocollo di coordinamento come in YSimulator `YSimulator/YServer/server.py`; i client che hanno completato contano per `min_to_start` (Q-11); i client scaduti sono tolti prima di ogni controllo della barriera (Q-10); il database è aperto da `DatabaseManager` (migrazioni, Redis opzionale) e il server espone `reset_experiment` e `change_database` (Q-13); nomi YDating -> YForum |
| `YForum/YClient/client.py` | YDating | `YDating/YClient/client.py` | `7279981` | `68031de45ab4d3b2eb888a8a7b363a75ba2ffd0b161972b8f1532cda01dfaa66` | no | solo il ciclo vuoto (registrazione, ciclo degli slot senza azioni, heartbeat, record di avanzamento, completamento); niente agenti, policy, LLM, annotazioni, memoria, federazione; nomi YDating -> YForum |
| `run_server.py` | YDating | `run_server.py` | `7279981` | `b44911003b834db594513b0211d15d15c16acab67cc6ec1a6adaa50b59b01b12` | no | configurazione del server ridotta a seed, simulation, logging, redis, reset_db, modules e perspective_api; sezioni di federazione e di dominio rimosse; F2: `reset_db` è applicato dal server, `redis` è passato; nomi YDating -> YForum |
| `run_client.py` | YDating | `run_client.py` | `7279981` | `067d66e29f503ffca92f89e969df13fd658f34f67a2549c7ffe6b496a237fd4e` | no | niente override dei prompt, popolazione e agenti (arrivano con F5 e F6); il file di riepilogo prende il nome del client (niente ':' nei nomi dei file); nomi YDating -> YForum |
| `run_offline_gateway.py` | YDating | `run_offline_gateway.py` | `7279981` | `7bdd3a8eb8db2b4ab419e083926931f7cdcbd3e52393f6f38df591f32e09c4ad` | no | stub che risponde 501: le operazioni arrivano con la fase dei partecipanti umani (F11); nomi YDating -> YForum |
| `scripts/run_local.sh` | YDating | `scripts/run_local.sh` | `7279981` | `1d3ab45c26029b598fad730311ebd786f2da865bd16283809f786c447f0f3cc6` | sì | nessuna |

File di YForum che non sono copie: `YForum/prompts_internal.json` (pacchetto dei prompt, vuoto in F1: le chiavi
del forum arrivano in F6), i modelli (`YForum/YServer/classes/models.py`, `sequences.py`, `YForum/YServer/federation/tables.py`:
i 33 modelli e le 11 tabelle di federazione di YServerReddit con gli identificatori di D-1, scritti da zero a partire da
`docs/parity/schema.md`), `YForum/legacy_ids.py`, `YForum/utils/schema_snapshot.py` e `YForum/YServer/classes/seed_data.py`
(le 28 emozioni della tabella `emotions` di `data_schema/database_clean_server.db`: l'uguaglianza si verifica per contenuto in
`tests/test_models.py`, non per sha256, perché il checkout del riferimento non ha un commit da citare).
