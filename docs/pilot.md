# Pilota di F6 e lettura alla cieca

Scopo: vedere che gli agenti a modello linguistico di YForum girano da soli per 100 agenti x 3 giorni senza errori e che
un lettore non distingue in modo sistematico i loro thread da quelli del riferimento (YServerReddit + YClientReddit).
Il controllo è della persona (gate G6); gli strumenti qui sotto preparano tutto il resto.

## Cosa serve

* Un modello locale con interfaccia compatibile con OpenAI (Ollama, vLLM, llama.cpp server): un URL tipo
  `http://127.0.0.1:11434/v1` e il nome del modello. **Lo stesso modello e gli stessi parametri per i due stack.**
* Le cartelle `YServerReddit` e `YClientReddit` (commit congelati di `docs/parity/reference.md`) accanto a questo repository,
  o `YFORUM_REF_ROOT` che le indica.
* Tempo: con un modello reale un giorno di 100 agenti fa migliaia di chiamate; il comando di un singolo passo dell'harness
  del gate ha un limite, il pilota è riprendibile (un segmento = un giorno, ripartenza dal database).

## Ambiente

Un solo ambiente serve per YForum e per il lato di riferimento del pilota (Python 3.10 o più recente):

```bash
python -m venv ~/.venvs/yforum && . ~/.venvs/yforum/bin/activate      # oppure: conda create -n yforum python=3.11 && conda activate yforum
pip install -r requirements-dev.txt -r requirements-reference.txt
PYTHON=$(which python) scripts/run_gate_tests.sh G6                   # PYTHON deve essere quello dell'ambiente
```

`requirements-reference.txt` elenca ciò che YServerReddit e YClientReddit richiedono con gli annotatori pesanti spenti
(Flask e le sue estensioni, vaderSentiment, nltk, feedparser, beautifulsoup4, networkx, psutil; non servono torch,
sentence-transformers, detoxify, perspective). Il gate controlla l'ambiente prima di fare qualsiasi cosa
(`scripts/gate_preflight.py`): interprete, moduli, e con `YF_G6_LLM_URL` che `<url>/models` risponda e elenchi il modello.
Se manca qualcosa stampa un solo messaggio ed esce con codice 3, senza eseguire niente e senza toccare `docs/gates/G6-report.md`.
Con `YF_G6_STATE` solo i passi riusciti sono ripresi (per lo stesso commit); quelli falliti si rieseguono
(`YF_GATE_KEEP_FAILED=1` li conserva, per cercare l'errore).

## Come si esegue

Il modo più corto (esegue anche i controlli automatici di G6 e scrive `docs/gates/G6-report.md`):

```bash
export YFORUM_REF_ROOT=<cartella con YServerReddit, YClientReddit e YSimulator>
YF_G6_LLM_URL=http://127.0.0.1:11434/v1 YF_G6_LLM_MODEL=<modello> YF_G6_TIMEOUT=3000 \
  YF_G6_STATE=/tmp/g6real scripts/run_gate_tests.sh G6
```

Solo il pilota, a mano:

```bash
# YForum: 100 agenti x 3 giorni, un giorno per chiamata (si ripete finché risponde "done")
python scripts/f5_run.py run --out runs/pilot_yf --agents 100 --days 3 --seed 1 --segment-days 1 --timeout 3000 \
  --llm-model <modello> --llm-backend compat --llm-url http://127.0.0.1:11434/v1
# riferimento: stessa scala, stesso modello (la configurazione è quella di baseline-scenarios.md, annotazione delle emozioni spenta)
python tools/run_baseline.py --reference-server ../YServerReddit --reference-client ../YClientReddit \
  --scenario stub_model --seed 1 --agents 100 --days 3 --out runs/pilot_ref --timeout 3000 \
  --llm-url http://127.0.0.1:11434/v1 --llm-model <modello>
# materiale per la lettura
python tools/pilot_export.py --yforum-db runs/pilot_yf/database_server.db \
  --reference-db runs/pilot_ref/stub_model/seed1/server.db --out runs/blind --n 20 --seed 1
```

(`--scenario stub_model` è il nome del riferimento per "agenti a modello linguistico"; con `--llm-url` il modello è quello
indicato e lo stub non è interpellato.)

Senza `--llm-url`/`YF_G6_LLM_URL` il pilota usa lo stub deterministico dei due stack: serve a provare che la corsa termina
senza errori, **non** alla lettura alla cieca (lo stub del riferimento non risponde alla scelta del bersaglio nel thread e
produce thread più poveri per costruzione; lo stub di YForum la risponde).

## Protocollo della lettura alla cieca

1. `runs/blind/blind_threads.md` contiene 40 thread (T01..T40): 20 di YForum e 20 del riferimento, mescolati con il seme
   `--seed`. Gli autori sono rinominati A, B, C per thread; non ci sono id, round, nomi utente né tracce del database.
   I thread con almeno un commento sono scelti per primi; se non bastano, si completa con post senza risposte.
2. Il lettore non apre `blind_key.json` finché non ha finito. Per ogni thread scrive: (a) "YForum" o "riferimento", (b) la
   fiducia (1 bassa, 3 alta), (c) un motivo in una riga.
3. Si conta la quota di risposte giuste, separatamente per le due sorgenti. Una lettura "senza distinzione sistematica" è
   una quota giusta vicina al 50 % (con 40 thread, fra 12 e 28 giuste a un livello di circa il 95 %: prova binomiale a due
   code) e nessun motivo ricorrente (stessa frase, stessa struttura, stessa lunghezza) che separi le due sorgenti.
4. Se la lettura distingue: i motivi scritti dicono dove guardare (prompt, parametri, struttura, lunghezza). Ogni differenza
   di prompt rispetto al riferimento è un no-go senza deviazione approvata (G6).
5. Si ripete con un secondo seme (`--seed 2` del pilota e dell'export) se la prima lettura è al limite.

## Cosa non è nel pilota

Memoria dell'agente, affetto proattivo, stress/ricompensa, dinamica delle opinioni, notizie, immagini e federazione non
sono in F6 (vedi `docs/parity/llm-calls.md`). Il riferimento ha la memoria accesa di default: nella corsa di confronto la
baseline lo disattiva o no secondo la configurazione registrata in `baseline-scenarios.md`; la differenza è la deviazione
DV-6. Va tenuta presente leggendo: effetti come richiami a discussioni precedenti non compariranno in YForum.
