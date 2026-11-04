# Riferimento congelato (D-2, opzione A)

Branch `federation` di ciascun repository. Il riferimento è in sola lettura.

| Repository | Commit |
|---|---|
| YServerReddit | `efc237a` |
| YClientReddit | `7339e56` |
| YSimulator | `2fc1721` |
| YSocial | `7c716b1e` |

Verificati in F0 con `git log -1` in ciascun repository (stato pulito per i tre repository esterni).

## Esiti delle decisioni di progetto (piano §8)

| ID | Esito |
|---|---|
| D-1 | **B** — identificatori UUID in stringa, per coerenza con YSimulator (diverso dal default raccomandato A) |
| D-2 | A — commit attuali del branch `federation` |
| D-3 | A — copia con provenienza e hash |
| D-4 | A — gate con "go" della persona: G0, G2, G3, G6, G11, G12, G13 |
| D-5 | A — modifiche a YSocial in F12 nel branch `forum-hpc-integration` |
| D-6 | A — equivalenza statistica entro la variabilità tra seed del riferimento |
| D-7 | A — prestazioni: 1 client non peggiore del riferimento, miglioramento monotono fino a 8 client; soglie numeriche proposte dopo la baseline |
| D-8 | Branch `yforum/dev`, gruppo plugin HPC, Python >= 3.10, versione 0.1.0 |

### Conseguenze di D-1 (UUID) da gestire nelle fasi successive

- Ordine cronologico: con UUID l'ordine per id non coincide più con l'ordine di inserimento. Serve una colonna di ordinamento esplicita (round/slot più numero di sequenza assegnato dal server) per feed cronologici e timeline; da decidere in F2 e registrare in `docs/decisions.md`.
- Compatibilità: YWeb e la federazione leggono chiavi intere; l'impatto va chiarito in F2 e in F12.
- Il test differenziale degli elenchi ordinati (F4) confronta contenuti e ordine logico, non gli id grezzi.
