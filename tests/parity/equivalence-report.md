# Rapporto di equivalenza e prestazioni (F13)

Generato da `scripts/f13_campaign.py report`; non si modifica a mano. Soglie: `tests/parity/thresholds.md` §2, mai cambiate qui.

## Esito per scenario

| Scenario | Seed per stack | Metriche confrontate | (a) entro 1σ | (b) Mann-Whitney/KS con Holm | Esito |
|---|---|---|---|---|---|
| `rule_based` | 20 | 84 | sì (0 su 47 fuori) | sì (0 rifiutate) | **nelle soglie** |
| `stub_model` | 20 | 84 | no (1 su 55 fuori) | sì (0 rifiutate) | **fuori soglia** |

## Scenario `rule_based`

100 agenti × 3 giorni, 1 client, seed 1–20 su entrambi gli stack. Metriche con media quasi nulla (< 1 su entrambi gli stack) valgono solo per il criterio (b).

Nessuna metrica fuori soglia.

Metriche scalari principali:

| Metrica | Riferimento (media, σ) | YForum (media, σ) | z | (a) |
|---|---|---|---|---|
| `agents_active_any` | 70.85 (3.15) | 70.25 (3.998) | -0.1905 | sì |
| `comment_depth_avg` | 1.898 (0.3967) | 2.133 (0.6691) | 0.5924 | sì |
| `comments` | 90.15 (9.063) | 93.7 (9.212) | 0.3917 | sì |
| `comments_per_user.gini` | 0.6308 (0.0349) | 0.6447 (0.03857) | - | - |
| `comments_per_user.max` | 4.95 (1.05) | 5.65 (1.089) | 0.6666 | sì |
| `comments_per_user.mean` | 0.8484 (0.08494) | 0.8801 (0.08431) | - | - |
| `comments_per_user.median` | 0.4 (0.4757) | 0.45 (0.5104) | - | - |
| `comments_per_user.n` | 106.2 (0.4443) | 106.5 (0.7592) | 0.4502 | sì |
| `comments_per_user.p90` | 2.35 (0.4894) | 2.4 (0.5026) | 0.1022 | sì |
| `comments_per_user.share_zero` | 0.4955 (0.04121) | 0.5008 (0.04736) | - | - |
| `comments_per_user.std` | 1.077 (0.1125) | 1.161 (0.06421) | 0.7432 | sì |
| `follower_in_degree.gini` | 0 (0) | 0 (0) | - | - |
| `follower_in_degree.max` | 0 (0) | 0 (0) | - | - |
| `follower_in_degree.mean` | 0 (0) | 0 (0) | - | - |
| `follower_in_degree.median` | 0 (0) | 0 (0) | - | - |
| `follower_in_degree.n` | 106.2 (0.4443) | 106.5 (0.7592) | 0.4502 | sì |
| `follower_in_degree.p90` | 0 (0) | 0 (0) | - | - |
| `follower_in_degree.share_zero` | 1 (0) | 1 (0) | - | sì |
| `follower_in_degree.std` | 0 (0) | 0 (0) | - | - |
| `follows` | 0 (0) | 0 (0) | - | - |
| `hashtag_uses` | 0 (0) | 0 (0) | - | - |
| `mentions` | 0 (0) | 0 (0) | - | - |
| `posts` | 39.55 (4.174) | 39.3 (5.069) | -0.0599 | sì |
| `posts_per_user.gini` | 0.7625 (0.03055) | 0.7702 (0.03087) | - | - |
| `posts_per_user.max` | 3.2 (0.8335) | 3.3 (0.9234) | 0.12 | sì |
| `posts_per_user.mean` | 0.3722 (0.03924) | 0.3692 (0.04789) | - | - |
| `posts_per_user.median` | 0 (0) | 0 (0) | - | - |
| `posts_per_user.n` | 106.2 (0.4443) | 106.5 (0.7592) | 0.4502 | sì |
| `posts_per_user.p90` | 1.15 (0.3663) | 1.05 (0.2236) | -0.273 | sì |
| `posts_per_user.share_zero` | 0.7134 (0.0256) | 0.719 (0.03528) | - | - |
| `posts_per_user.std` | 0.6647 (0.09136) | 0.6703 (0.06568) | - | - |
| `posts_shares` | 0 (0) | 0 (0) | - | - |
| `posts_with_topic` | 129.7 (10.54) | 133 (9.194) | 0.313 | sì |
| `reactions_total` | 133.6 (11.03) | 141.9 (11.96) | 0.7523 | sì |

## Scenario `stub_model`

100 agenti × 3 giorni, 1 client, seed 1–20 su entrambi gli stack. Metriche con media quasi nulla (< 1 su entrambi gli stack) valgono solo per il criterio (b).

Fuori soglia:

| Metrica | Riferimento (media, σ) | YForum (media, σ) | z | p Holm |
|---|---|---|---|---|
| `per_day.follows[2]` | 3.5 (1.638) | 5.25 (2.099) | 1.068 | 0.9451 |

Metriche scalari principali:

| Metrica | Riferimento (media, σ) | YForum (media, σ) | z | (a) |
|---|---|---|---|---|
| `agents_active_any` | 68.65 (4.511) | 68.35 (4.196) | -0.06651 | sì |
| `comment_depth_avg` | 2.031 (0.4889) | 1.866 (0.3294) | -0.338 | sì |
| `comments` | 71.9 (7.913) | 74.45 (5.463) | 0.3222 | sì |
| `comments_per_user.gini` | 0.7014 (0.03752) | 0.6863 (0.02772) | - | - |
| `comments_per_user.max` | 5.2 (1.196) | 5.1 (0.8522) | -0.08358 | sì |
| `comments_per_user.mean` | 0.6732 (0.07395) | 0.6992 (0.04872) | - | - |
| `comments_per_user.median` | 0 (0) | 0 (0) | - | - |
| `comments_per_user.n` | 106.8 (0.6156) | 106.5 (0.7592) | -0.5686 | sì |
| `comments_per_user.p90` | 2.05 (0.2236) | 2.05 (0.2236) | 0 | sì |
| `comments_per_user.share_zero` | 0.5894 (0.0444) | 0.5712 (0.02696) | - | - |
| `comments_per_user.std` | 1.022 (0.09523) | 1.025 (0.1019) | 0.02519 | sì |
| `follower_in_degree.gini` | 0.9776 (0.00615) | 0.975 (0.006691) | - | - |
| `follower_in_degree.max` | 6.75 (2.489) | 7.05 (2.625) | 0.1205 | sì |
| `follower_in_degree.mean` | 0.1151 (0.03098) | 0.1259 (0.03687) | - | - |
| `follower_in_degree.median` | 0 (0) | 0 (0) | - | - |
| `follower_in_degree.n` | 106.8 (0.6156) | 106.5 (0.7592) | -0.5686 | sì |
| `follower_in_degree.p90` | 0 (0) | 0 (0) | - | - |
| `follower_in_degree.share_zero` | 0.9659 (0.01093) | 0.9624 (0.01223) | - | - |
| `follower_in_degree.std` | 0.7568 (0.2152) | 0.7895 (0.2395) | - | - |
| `follows` | 12.5 (3.456) | 13.75 (3.945) | 0.3616 | sì |
| `hashtag_uses` | 24.25 (4.621) | 23.65 (4.557) | -0.1298 | sì |
| `mentions` | 71.9 (7.913) | 74.45 (5.463) | 0.3222 | sì |
| `posts` | 42.35 (4.626) | 42.85 (5.451) | 0.1081 | sì |
| `posts_per_user.gini` | 0.7577 (0.03482) | 0.7548 (0.03204) | - | - |
| `posts_per_user.max` | 3.3 (0.6569) | 3.15 (0.5871) | -0.2283 | sì |
| `posts_per_user.mean` | 0.3965 (0.04244) | 0.4025 (0.05107) | - | - |
| `posts_per_user.median` | 0 (0) | 0 (0) | - | - |
| `posts_per_user.n` | 106.8 (0.6156) | 106.5 (0.7592) | -0.5686 | sì |
| `posts_per_user.p90` | 1.05 (0.2236) | 1.15 (0.3663) | 0.4472 | sì |
| `posts_per_user.share_zero` | 0.7004 (0.0363) | 0.6985 (0.03589) | - | - |
| `posts_per_user.std` | 0.6963 (0.06234) | 0.696 (0.06914) | - | - |
| `posts_shares` | 0 (0) | 0 (0) | - | - |
| `posts_with_topic` | 114.2 (9.749) | 117.3 (6.506) | 0.3129 | sì |
| `reactions_total` | 97.65 (11.04) | 101.5 (10.06) | 0.3488 | sì |

## Un client contro il riferimento

Round al secondo medi sui seed (100 agenti × 3 giorni, 1 client, stessa macchina). Soglia D-7: YForum non è più lento del riferimento (margine di misura 10 %).

| Scenario | Riferimento | YForum | YForum / riferimento | D-7 |
|---|---|---|---|---|
| `rule_based` | 4.158 | 21.18 | 5.095× | sì |
| `stub_model` | 2.095 | 6.339 | 3.026× | sì |

## Prestazioni (D-7)

1000 agenti × 3 giorni, seed 1, regola base. Round al secondo = slot simulati / tempo reale dei segmenti. Misurato su una macchina di prova (vedi `nproc` nelle note): i valori assoluti dipendono dall'hardware, conta la crescita con i client.

| Client | Round/s | Azioni rifiutate | vs 1 client |
|---|---|---|---|
| 1 | 2.504 | 0 | 1× |
| 2 | 2.793 | 0 | 1.115× |
| 4 | 2.875 | 0 | 1.148× |
| 8 | 2.759 | 0 | 1.102× |

Soglia D-7 (crescita monotona, almeno 1,5× a 4 client rispetto a 1): 1.148× a 4 client, non soddisfatta su questa macchina. I client, il server e Ray condividono le stesse CPU: il risultato dipende dal numero di core (vedi `nproc` nelle note).

## Note e limiti

- **Copertura.** Questa esecuzione confronta due dei sette scenari di `thresholds.md` §4 (`rule_based` e `stub_model`, 100 agenti × 3 giorni, 20 seed per stack) e misura la scalabilità a 1.000 agenti × 3 giorni. Non coperti qui: moderazione e segnalazioni, memoria con embedding, opinion dynamics e stress/reward, federazione a due piattaforme, 14 giorni, 10.000 agenti, modello locale e PostgreSQL (non supportato in questa versione).
- **`stub_model`.** Lo scenario è la configurazione del riferimento tradotta da `tools/translate_config.py`. Una metrica su 55 è fuori da 1σ (`per_day.follows[2]`, z ≈ 1,07) e nessuna è rifiutata dal test (b): con 55 metriche e una banda di 1σ qualche scarto è atteso. Da approvare come deviazione statistica o da riesaminare con più seed.
- **Navigazione dei thread (DV-22).** Nel riferimento la chiave `agents.thread_browse_mode`, se assente, vale `"None"` e spegne la navigazione dei thread; YForum, col default `llm`, la accende. Il primo confronto `stub_model` (con la navigazione accesa in YForum) dava 18 metriche su 55 fuori da 1σ e 10 rifiutate dal test (b), tra cui commenti 73 contro 51; con lo scenario del riferimento (navigazione spenta) rientra. Vedi `tests/parity/reference-anomalies.md` e `deviations.md`.
- **Prestazioni.** A 100 agenti × 3 giorni con 1 client YForum è più veloce del riferimento (soglia D-7 soddisfatta). La crescita con i client a 1.000 agenti è debole su questa macchina (client, server e Ray sulle stesse 4 CPU): la soglia di 1,5× a 4 client non è soddisfatta qui e va misurata su una macchina con più core. Il G5 aveva misurato 1,38× a 4 client (1.000 agenti × 7 giorni) su un'altra macchina.
- **Da fare sul tuo Mac / su un cluster.** `python scripts/f13_campaign.py all --out RUNS --k 20` per la campagna piena; le prestazioni a 10.000 agenti e a 8 client con GPU; gli scenari non coperti qui.

## Ambiente

4 CPU, Linux-6.8.0-138-generic-aarch64-with-glibc2.35, Python 3.10.12, Ray 2.60.0. Il riferimento e YForum girano sulla stessa macchina, un processo per componente, SQLite.

## Come rifarlo

```
python scripts/f13_campaign.py all --out RUNS --k 20 --scenarios rule_based stub_model
```

Le deviazioni approvate sono elencate in `tests/parity/deviations.md`; il rapporto non ne nasconde nessuna: una metrica fuori soglia appare qui anche se ha una deviazione registrata.
