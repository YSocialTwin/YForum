# Baseline dei test del riferimento

Commit congelati: vedi `reference.md`. Esecuzione in un ambiente pulito con Python 3.13,
Flask 3.1.3, SQLAlchemy 2.1.8, numpy 2.5.3, langchain 1.4.8 (la versione di langchain è oltre
il vincolo `<0.4` dei requisiti del client: l'esito va riconfermato con le versioni fissate
sul computer di sviluppo prima di G0).

| Suite | Passati | Falliti | Saltati |
|---|---|---|---|
| YServerReddit `tests/` | 79 | 0 | 0 |
| YClientReddit `tests/` | 218 | 3 | 40 |

## Test già rossi nel riferimento (non contano come regressioni di YForum)

Tutti in `tests/test_length_enforcement.py` di YClientReddit, stessa causa
(`AttributeError: 'Agent' object has no attribute 'emotions'` in `base_agent.py`):

- `test_enforce_text_limits_comment_trims_when_over_limit`
- `test_enforce_text_limits_post_uses_post_caps`
- `test_clean_text_preserves_period_spacing_and_hyphen`

Da verificare se la causa è l'ambiente o un difetto del riferimento (voce aperta in `docs/decisions.md`).

## Saltati

I 40 saltati sono per lo più `test_prompt_render_equivalence` ("template non valutabile da solo")
e `test_memory_language` ("yclient-memory senza supporto della lingua"). I test che richiedono
detoxify o modelli scaricati non sono stati eseguiti per assenza dei pacchetti: esito SKIPPED dichiarato.

## Nota sull'ambiente locale

Sulla VM locale i test del server davano 25 errori "no such table" per mancanza di spazio
su disco della VM, non per un difetto del riferimento: nell'ambiente pulito passano tutti.
