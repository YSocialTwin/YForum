# Proposta di soglie e scenari della campagna F13 (da approvare a G0)

Stato: **proposta**. Le soglie numeriche definitive dipendono dalla tua approvazione (D-6, D-7).
I numeri della baseline sono in `baseline-metrics.json`; gli scenari in `baseline-scenarios.md`.

## 1. Che cosa si confronta

| Strato | Criterio | Soglia |
|---|---|---|
| Contratto delle rotte (golden) | stesso stato, stessi campi, stessi valori per input validi | 0 differenze (dopo normalizzazione dei timestamp); per input non validi: stessa classe di stato (Q-4) |
| Annotazioni (VADER, emozioni, tossicità, topic, hashtag, menzioni) | stesse funzioni su un corpus fisso | 0 differenze |
| Prompt resi | hash SHA-256 per chiave e per punto di chiamata | 0 differenze (salvo deviazioni registrate) |
| Formule (stress/reward, opinion dynamics) | stessi ingressi, stesse uscite numeriche | differenza assoluta ≤ 1e-9 |
| Dinamiche aggregate | equivalenza statistica fra stack (sotto) | vedi §2 |
| Riproducibilità | stesso seed, 1 client, due esecuzioni: database identico | 0 differenze (il riferimento lo fa, vedi baseline) |
| Prestazioni | throughput in round/s | vedi §3 |

## 2. Equivalenza statistica (D-6, opzione A)

Perché le soglie non siano arbitrarie, la variabilità di riferimento è quella **tra seed del riferimento**.

- **Campione.** K = 20 seed per scenario e per stack (riferimento e YForum). La baseline ha 3 seed:
  sono pochi per stimare una deviazione standard (le singole esecuzioni costano 35 s e circa 110 s),
  quindi F13 ripete la baseline con K = 20 e sostituisce i numeri di F0.
- **Metriche.** Per ciascuna: post, commenti, reazioni (like e dislike), follow, unfollow, segnalazioni,
  uso di hashtag, menzioni, profondità media dei thread, indice di Gini dei post per utente,
  quota di agenti mai attivi, profilo di attività per giorno e per slot, grado entrante dei follower.
- **Criterio di accettazione**, per ogni metrica m: (a) |media_YF − media_rif| ≤ 1 × σ_rif(m), dove σ_rif è la deviazione
  standard tra i 20 seed del riferimento; (b) test di Mann–Whitney (o Kolmogorov–Smirnov per le distribuzioni)
  con correzione di Holm sull'insieme delle metriche, α = 0,05: nessuna differenza significativa.
  Per le metriche con media quasi nulla (follow del rule-based) si usa il solo criterio (b).
- **Non conta.** Il confronto traiettoria per traiettoria con seed uguale: le scritture concorrenti e la barriera Ray
  ordinano diversamente da Flask, quindi solo l'esperimento a 1 client con seed fisso è riproducibile esattamente
  *dentro* uno stack, non *fra* stack.

Ordini di grandezza osservati nella baseline (3 seed, 100 agenti, 3 giorni; solo indicativi):

| Metrica | rule_based media (std) | stub_model media (std) |
|---|---|---|
| post | 40,3 (8,7) | 43,3 (8,0) |
| commenti | 97,3 (8,1) | 79,3 (8,6) |
| reazioni | 138,7 (10,1) | 106,3 (7,2) |
| follow | 0 (0) | 13,3 (8,1) |

La deviazione fra seed è circa il 7–22 % della media per post, commenti e reazioni e il 46–61 % per follow e segnalazioni:
per queste ultime serve K grande o un test non parametrico.

## 3. Prestazioni (D-7, opzione A)

Baseline di riferimento (100 agenti × 3 giorni, 1 client, server corretto per il difetto delle reazioni, vedi Q-5):
rule_based circa 2,1 round/s; stub_model circa 0,70 round/s.

Proposta (da approvare): a 1 client YForum non è più lento del riferimento su entrambi gli scenari (≥ 2,1 e ≥ 0,70 round/s,
con margine di misura del 10 %); su uno scenario più grande (1000 agenti × 3 giorni) il throughput cresce in modo
monotono con 1, 2, 4 e 8 client, con almeno 1,5× a 4 client rispetto a 1.

## 4. Scenari della campagna F13

1. **rule_based** 100 agenti × 3 giorni (baseline).
2. **stub_model** 100 agenti × 3 giorni (baseline).
3. **moderazione e segnalazioni**: agenti LLM stub con azione `report` abilitata e messaggi di sistema.
4. **memoria**: modalità `subtle_forum` con embedding disattivato (percorso lessicale) e con embedding stub.
5. **opinion dynamics** (bounded_confidence) e **stress/reward** abilitati.
6. **federazione** a due piattaforme (con i test di federazione del riferimento come ora di verità).
7. **scala**: 1000 agenti × 3 giorni a 1, 2, 4, 8 client (prestazioni).

## 5. Rischi per l'equivalenza che la baseline ha già mostrato

- Gli agenti rule-based non seguono mai (probabilità 0 sotto `YClientBase`) e producono testo costante: sono degeneri
  per follow, hashtag, menzioni, sentiment. Lo scenario 2 copre questi percorsi.
- Lo stub risponde in base a un hash del prompt: qualunque differenza di prompt in YForum sposta le traiettorie.
  Per questo il confronto dei prompt resi (hash) viene prima di quello statistico.
- Tre giorni non raggiungono uno stato stazionario e il recommender per popolarità concentra i commenti in pochi thread.
