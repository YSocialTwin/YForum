# Rapporto del gate G2 (persona)

Esito di G2: **GO su decisioni della persona (2026-11-04), limitato alle risposte elencate in questo rapporto; la deviazione sulle query di YWeb (Q-17 = A) è accettata, non superata.**

Controlli automatici: **PASS**. Fase F2: modello dati, migrazioni, configurazione. Commit `d2b2f3d`, 2026-11-04 (UTC).

Generato da `scripts/run_gate_tests.sh G2`; non si modifica a mano. G2 è un gate **della persona**: lo script raccoglie le evidenze e non decide. Un esito PASS dei controlli automatici non è un'approvazione; le risposte della persona sono lette da `docs/decisions.md` e da `docs/parity/schema_allowlist.md` e il gate vale solo per quelle.

## Controlli eseguiti

| Controllo | Esito | Evidenza |
|---|---|---|
| Lint come nella CI (flake8, black, isort) | PASS | `lint passed` |
| Test della CI (marker unit e integration, con riferimenti e PostgreSQL se disponibili) | PASS | `287 passed, 5 deselected in 45.61s` |
| Schema diff: nessuna differenza non ammessa (scripts/schema_diff.py, tre schemi congelati) | PASS | `1 passed (not allowed: 0)` |
| Migrazioni: conteggi uguali, mappa degli id reversibile, idempotenza | PASS | `73 passed in 13.80s` |
| Configurazione: schemi, validatore offline con il percorso della chiave, traduzione | PASS | `23 passed in 1.03s` |
| Compatibilita YWeb: query riscritte in Core su database di riferimento e YForum | PASS | `15 passed in 18.43s` |
| Inventario YWeb e verdetti aggiornati (rigenerati e confrontati con docs/parity) | PASS | `1 passed (up to date)` |
| Checklist di adattamento di YWeb per F12 aggiornata (rigenerata e confrontata) | PASS | `1 passed (up to date)` |
| Regressione G1: ciclo vuoto su Ray locale (marker ray) | PASS | `4 passed, 288 deselected in 45.55s` |
| Nessun processo Ray orfano | PASS | `0 nuovi processi` |

PostgreSQL 16 raggiungibile: i test PostgreSQL sono stati eseguiti.

## Criteri di G2, uno per uno

| Criterio (piano) | Stato | Evidenza |
|---|---|---|
| Differenze di schema = 0 fuori dalla lista | verificato dal codice | `not allowed in total: 0` (tre schemi congelati: clean, migrated, migrated_federation) |
| Ogni voce della lista approvata dalla persona | **approvata dalla persona (2026-11-04)** | 18 voci (A-1 ... A-18) in `docs/parity/schema_allowlist.md`; la regola per ogni voce è verificata da `tests/test_schema_diff.py` |
| Le migrazioni riescono | verificato dal codice | test di migrazione, conversione e idempotenza (riga "Migrazioni" sopra): `73 passed in 13.80s` |
| Le query di YWeb riescono | **NON SODDISFATTO: deviazione nota, accettata dalla persona con Q-17 = A (YWeb si adatta in F12), non un esito positivo** | vedi sotto: 4 database su 4 con query in errore o con risultato diverso; punti da cambiare in `docs/parity/yweb_adaptation_f12.md` |
| No-go se una colonna letta da YWeb manca o cambia tipo logico | **condizione verificata; accettata dalla persona con Q-17 = A** | **Logical type of columns YWeb reads:** 81 columns of the experiment models that YWeb declares as integer are strings in YForum (allowlist entry A-1, UUID ids, D-1). Gate G2 reads: no-go if a column read by YWeb changes logical type. **This criterion is met by design and needs the decision of the person** (see below).; **Missing columns:** 0 columns that the reference has and YForum lacks; 3 columns that YWeb declares and neither the reference nor YForum has (YWeb adds them itself, see below). |

## Verdetto di YWeb sotto UUID

| Database | same | order | different | error |
| --- | --- | --- | --- | --- |
| SQLite, converted ids | 22 | 0 | 2 | 7 |
| SQLite, new ids | 14 | 4 | 6 | 7 |
| PostgreSQL, converted ids | 13 | 0 | 0 | 18 |
| PostgreSQL, new ids | 10 | 1 | 2 | 18 |

Le cause, le righe di YWeb coinvolte e che cosa dovrebbe cambiare sono in `docs/parity/yweb_compat.md` e `docs/parity/yweb_queries.md`; la decisione è Q-17 in `docs/decisions.md`. YWeb non è stato modificato.

## Decisioni della persona (registrate in `docs/decisions.md`, righe "Esito G2")

- Q-17 = A: id UUID, YWeb si adatta in F12; nessun default di database in YForum; Q-16 resta A.
- Q-12 = B: `rounds` scritta da 0 (giorno 0, ora 0), orologio interno da 1, `seq` da 1.
- Q-10 = B e Q-11 = B confermate come implementate; Q-14, Q-15, Q-18, Q-19, Q-21: scelte provvisorie accettate.
- Q-13 e Q-20: nessuna risposta separata (Q-13 resta provvisoria, Q-20 è risolta da Q-12).
- Le 18 voci A-1 ... A-18 dell'elenco delle differenze di schema sono approvate.
- Nessuna approvazione oltre a queste risposte.

## Note

- Test CI: `287 passed, 5 deselected in 45.61s`. Test Ray (G1 di regressione): `4 passed, 288 deselected in 45.55s`.
- Un database di riferimento (`dummy.db`) è corrotto e `small.db` è quasi vuoto: vedi Q-19.
- I test marcati `ray` restano fuori dalla CI.

## Avanzamento per fase (`scripts/parity_status.py`)

```
Phase Status     Routes  Covered  Gate / title
F0    fatta           0        0  G0 (persona): Baseline, congelamento del riferimento, inventario
F1    fatta           7        7  G1 (automatico): Scheletro del repository e ciclo vuoto
F2    fatta           2        2  G2 (persona): Modello dati, migrazioni, configurazione
F3    da fare        21        0  G3 (persona): Servizi server e processori di azione (nucleo)
F4    da fare         4        0  G4 (automatico): Recommender di contenuti e di follow
F5    da fare         0        0  G5 (automatico): Client, popolazione, scheduler, agenti rule-based
F6    da fare         0        0  G6 (persona): Livello LLM, prompt, agenti LLM
F7    da fare         4        0  G7 (automatico): Annotazioni
F8    da fare        12        0  G8 (automatico): Interessi, opinion dynamics, stress/reward, churn, voting
F9    da fare        11        0  G9 (automatico): Memoria degli agenti e log delle decisioni
F10   da fare         7        0  G10 (automatico): Notizie (RSS) e immagini
F11   da fare         5        0  G11 (persona): Federazione e partecipanti umani
F12   da fare         0        0  G12 (persona): Integrazione con YWeb e distribuzione
F13   da fare         0        0  G13 (persona): Campagna di equivalenza, prestazioni, documentazione, release candidate
Routes covered by finished phases: 9/73 (12%)
```

## Come rieseguirlo

```bash
pip install -r requirements-dev.txt
export YFORUM_REF_ROOT=<cartella con i checkout di riferimento>   # opzionale
export YFORUM_REF_DBS=<cartella dei database di esperimento>       # opzionale
export YFORUM_TEST_POSTGRES_URL=<url di un server PostgreSQL>      # opzionale
scripts/run_gate_tests.sh G2
```
