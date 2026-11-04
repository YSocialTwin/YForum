# Registro delle decisioni e delle domande aperte

## Q-1 — Test rossi del riferimento (F0)

3 test di `YClientReddit/tests/test_length_enforcement.py` falliscono con
`AttributeError: 'Agent' object has no attribute 'emotions'`.
Domanda: sono un difetto del riferimento (da non replicare) o un effetto delle versioni
delle dipendenze? Raccomandazione: verificarli sul tuo ambiente con le dipendenze fissate;
se falliscono anche lì, restano esclusi dalla baseline.

## Q-2 — Ordinamento cronologico con UUID (D-1 = B)

Con identificatori UUID l'ordine per id non rappresenta l'ordine di inserimento, ma le
modalità di `/read` (rchrono, ecc.) e `/timeline` dipendono da quell'ordine.
Raccomandazione: mantenere gli UUID come chiave primaria e aggiungere una colonna
`seq` (intero monotono assegnato dal server) usata per ordinamenti e spareggi; da
decidere a G2.
