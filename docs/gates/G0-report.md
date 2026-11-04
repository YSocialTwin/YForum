# Rapporto del gate G0 (persona)

Stato: **in attesa del tuo go**. Fase F0: baseline, congelamento del riferimento, inventario.

## Criteri del piano

| Criterio | Esito |
|---|---|
| Commit di riferimento confermati | Fatto: `reference.md` (D-2 = opzione A, hash verificati con `git log`) |
| `routes.csv` completo, ogni rotta con una fase | Fatto: 73 righe (verifica indipendente contro il conteggio dei decoratori), ogni riga ha una fase |
| Soglie approvate | **Da te**: proposta in `thresholds.md` |
| Decisioni D-1…D-8 con risposta | Fatto: D-1 = UUID, le altre con il default (`reference.md`) |
| No-go: una rotta mancante | Nessuna rotta mancante nell'inventario |
| No-go: test non deterministico del riferimento senza regola di normalizzazione | Nessuno: golden e baseline si rigenerano identici |

## Che cosa contiene F0

- `docs/parity/`: `reference.md`, `baseline-tests.md`, `routes.csv`, `schema.md` (33 modelli), `config-keys.md`, `prompt-keys.md` (51 + 52 + 52 chiavi con hash),
  `baseline-metrics.json`, `baseline-scenarios.md`, `thresholds.md`, `reference-anomalies.md`, `golden-exclusions.md`.
- `tools/`: `gen_routes.py`, `gen_inventories.py`, `record_golden.py` con `golden_steps/` (un gruppo per area), `check_golden_coverage.py`,
  `run_baseline.py`, `stub_llm_server.py`.
- `tests/golden/`: richieste/risposte e istantanee del database di 4 gruppi di scenari.

## Validazione eseguita

- Baseline dei test del riferimento: server 79/79; client 218 passati, 3 rossi preesistenti, 40 saltati (`baseline-tests.md`).
- Registrazione golden: due registrazioni complete consecutive producono file identici (`record_golden.py --check`).
- Copertura golden: 67 rotte su 73 con caso normale e caso limite; le 6 rimanenti sono motivate in `golden-exclusions.md`
  (`/share` normale, 5 rotte `/federation/*`).
- Baseline dinamiche: 2 scenari × 3 seed (100 agenti × 3 giorni), database identici a parità di seed con un solo client.

## Punti da rivedere e decisioni che ti servono (in `decisions.md`)

1. **Q-1** Tre test del client rossi nel riferimento (`test_length_enforcement`): da riverificare con le dipendenze fissate sul tuo ambiente.
2. **Q-2** Con UUID (D-1 = B) l'ordine per id non è più cronologico: proposta di una colonna `seq` assegnata dal server (decisione a G2).
3. **Q-3** Lo schema pulito del server non ha colonne di `websites`: `/news` risponde 500 nel registratore.
4. **Q-4** Replicare i difetti del riferimento o correggerli (raccomandato: replicare per input validi e classe di stato per input non validi).
5. **Q-5** `POST /reaction` cresce in modo esponenziale nel riferimento: la baseline usa una copia corretta; YForum non replica il difetto.
6. Soglie e scenari di F13 (`thresholds.md`): campione di 20 seed, criterio entro la variabilità fra seed più test con correzione di Holm; prestazioni da approvare.

## Limiti dichiarati

- Test e scenari sono stati eseguiti in un ambiente pulito con Python 3.13 e langchain 1.4.8 (oltre il vincolo `<0.4` del client): riconfermare sul tuo ambiente prima di chiudere G0.
- Esclusi dai golden: modalità stress/reward abilitata, pulizia dei client stale, rotte di federazione, `/share` normale (coperti nelle fasi indicate).
- I test che richiedono detoxify o modelli scaricati non sono stati eseguiti (SKIPPED dichiarato).

## Deviazioni dal piano

- L'ambiente locale non aveva spazio su disco sufficiente: i test del riferimento, i golden e gli scenari sono stati eseguiti in un ambiente cloud
  pulito, con una copia di sola lettura del riferimento (stessi commit); i risultati sono stati riportati in questo repository.
- I commit sono firmati con un'identità generica ("Claude (coding agent)") perché la VM non ha una identità git configurata.
