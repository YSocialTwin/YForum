# Rapporto del gate G1 (automatico)

Esito: **GO**. Fase F1: scheletro del repository e ciclo vuoto. Commit `635a65c`, 2026-11-04 (UTC).

Generato da `scripts/run_gate_tests.sh G1`; non si modifica a mano.

## Criteri del piano

| Criterio | Esito | Evidenza |
|---|---|---|
| Lint as in the CI (flake8, black, isort) | PASS | `lint passed` |
| Tests the CI runs (markers unit and integration, no cluster) | PASS | `153 passed, 4 deselected in 9.81s` |
| Provenance tests (hashes of the copied files, table) | PASS | `49 passed in 0.17s` |
| Independence test: no run-time import of YSimulator, y_web, y_server, y_client | PASS | `4 passed in 0.91s` |
| Offline validation of example/empty_cycle | PASS | `1 passed (valid)` |
| Empty cycle on local Ray with 1 and 3 clients, resume, run_local.sh (marker ray) | PASS | `4 passed, 153 deselected in 42.01s` |
| No orphan Ray process after the gate | PASS | `0 new Ray processes` |

Go se: la run vuota passa a 1 e a 3 client, la CI è verde, i test di provenienza e di non-dipendenza passano.
No-go se: compare un import runtime vietato o un processo Ray orfano.

## Run vuota con Ray

- `tests/test_empty_cycle.py::test_empty_cycle_with_n_clients[1] PASSED`
- `tests/test_empty_cycle.py::test_empty_cycle_with_n_clients[3] PASSED`
- `tests/test_empty_cycle.py::test_a_second_run_resumes_from_the_persisted_round PASSED`
- `tests/test_empty_cycle.py::test_run_local_script_with_three_clients PASSED`

## Note

- Provenienza: the origin hashes were compared with the reference checkouts.
- La CI di GitHub esegue gli stessi comandi di lint e di test (`.github/workflows/ci.yml`); qui sono eseguiti in locale, non su GitHub.
- I test marcati `ray` restano fuori dalla CI, come da convenzione.

## Avanzamento per fase (`scripts/parity_status.py`)

```
Phase Status     Routes  Covered  Gate / title
F0    fatta           0        0  G0 (persona): Baseline, congelamento del riferimento, inventario
F1    fatta           7        7  G1 (automatico): Scheletro del repository e ciclo vuoto
F2    da fare         2        0  G2 (persona): Modello dati, migrazioni, configurazione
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
Routes covered by finished phases: 7/73 (10%)
```

## Come rieseguirlo

```bash
pip install -r requirements-dev.txt
scripts/run_gate_tests.sh G1
```
