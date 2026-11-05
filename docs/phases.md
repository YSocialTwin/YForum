# Fasi di implementazione

Una riga per fase del piano. La colonna *Stato* è letta da `scripts/parity_status.py`
(valori: `da fare`, `in corso`, `fatta`). Il gate di una fase è `scripts/run_gate_tests.sh G<n>`;
i gate "persona" aspettano il go esplicito, quelli "automatico" proseguono se tutto passa.

| Fase | Titolo | Gate | Stato |
|---|---|---|---|
| F0 | Baseline, congelamento del riferimento, inventario | G0 (persona) | fatta |
| F1 | Scheletro del repository e ciclo vuoto | G1 (automatico) | fatta |
| F2 | Modello dati, migrazioni, configurazione | G2 (persona) | fatta |
| F3 | Servizi server e processori di azione (nucleo) | G3 (persona) | fatta |
| F4 | Recommender di contenuti e di follow | G4 (automatico) | fatta |
| F5 | Client, popolazione, scheduler, agenti rule-based | G5 (automatico) | fatta |
| F6 | Livello LLM, prompt, agenti LLM | G6 (persona) | fatta |
| F7 | Annotazioni | G7 (automatico) | in corso |
| F8 | Interessi, opinion dynamics, stress/reward, churn, voting | G8 (automatico) | in corso |
| F9 | Memoria degli agenti e log delle decisioni | G9 (automatico) | in corso |
| F10 | Notizie (RSS) e immagini | G10 (automatico) | in corso |
| F11 | Federazione e partecipanti umani | G11 (persona) | in corso |
| F12 | Integrazione con YWeb e distribuzione | G12 (persona) | da fare |
| F13 | Campagna di equivalenza, prestazioni, documentazione, release candidate | G13 (persona) | da fare |

Note sullo stato: F6 è "fatta": go di G6 dato dalla persona il 2026-11-05 con "procedi"; l'esito della lettura alla cieca non è stato comunicato nel messaggio (`docs/gates/G6-decision.md`). La colonna *Stato* deve contenere solo uno dei tre valori.

Il campo `phase` di `docs/parity/routes.csv` assegna ogni rotta del riferimento a una fase;
`scripts/parity_status.py` conta le rotte delle fasi `fatta`.

## Note per F12

YWeb si adatta agli id UUID di YForum (Q-17 = A, 2026-11-04): tipi stringa, `seq` per l'ordine, niente `int()` sugli id,
confronto con `'-1'`, inserimenti con `id` e `seq`, DDL di `reply_inbox_state` con colonne testo. L'elenco puntuale (file, riga,
funzione) è `docs/parity/yweb_adaptation_f12.md`; il criterio di accettazione è `docs/parity/yweb_compat.md` con tutti i verdetti `same`.
