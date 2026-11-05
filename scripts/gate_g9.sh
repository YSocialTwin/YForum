# Gate G9 (sourced by run_gate_tests.sh; uses its check(), rows, evidence, work, PY, commit, dirty, before, ray_pids).
# G9 is AUTOMATIC. Go only if: the ported tests pass (test_forum_memory_prompt_mode, test_high_affect_memory_callback,
# test_memory_language), the /memory/* routes and /log/agent_decision answer as the reference server (differential and golden
# replay), the scripted memory scenario (scripts/memory_scenario.py) recalls the same items as the reference, and Italian
# recall is at least 80% of English recall with the REAL embedding model (embeddinggemma through Ollama); a pilot with memory
# on fills the memory tables with valid rows and no rejected action. No-go if a write policy changes. "superato" only if every
# criterion was executed and met AND no F9 deviation awaits the person; otherwise "aperto" (or "non superato"). The check
# that needs Ollama and the model, and the ones that need yclient_memory, are SKIPPED where they are absent and then the gate
# stays "aperto" with the exact command to run on the machine that has them.
# Rollback per route: agents.memory_enabled, agents.decision_logging_enabled, agents.proactive_affect_enabled (client) and the
# server flags memory_reference_get_context_500 (reference behaviour of get_context) and memory_indexer.
# YF_G9_STATE=<folder> makes the steps resumable (only PASS rows). YF_G9_LLM_URL / YF_G9_EMBED_MODEL name the Ollama host and model.
state="${YF_G9_STATE:-}"; [ -z "$state" ] || mkdir -p "$state"
runs="${YF_G9_RUNS:-${state:+$state/runs}}"; runs="${runs:-$work/runs}"; mkdir -p "$runs"
refroot="${YFORUM_REF_ROOT:-$(cd "$repo/.." && pwd)}"
day_timeout="${YF_G9_TIMEOUT:-150}"
rcheck() {
  local name="$1"
  # only PASS rows are resumed: a failed step runs again (YF_GATE_KEEP_FAILED=1 keeps it, for debugging)
  if [ -n "$state" ] && [ -f "$state/$name.fail" ] && [ "${YF_GATE_KEEP_FAILED:-0}" != 1 ]; then
    rm -f "$state/$name.row" "$state/$name.log" "$state/$name.fail" "$state/$name.ev"
  fi
  # a passed row is resumed only for the same commit (a row of an older commit is stale and runs again)
  if [ -n "$state" ] && [ -f "$state/$name.row" ] && [ "$(cat "$state/$name.commit" 2>/dev/null)" != "$commit$dirty" ]; then
    rm -f "$state/$name.row" "$state/$name.log" "$state/$name.fail" "$state/$name.ev"
  fi
  if [ -n "$state" ] && [ -f "$state/$name.row" ]; then
    cat "$state/$name.row" >> "$rows"; cp "$state/$name.log" "$work/$name.log" 2>/dev/null || true
    if [ -f "$state/$name.fail" ]; then nogo=1; cat "$state/$name.ev" >> "$evidence"; fi
    echo "[$name] resumed from $state"; return 0
  fi
  local rows_before evidence_before; rows_before="$(wc -l < "$rows")"; evidence_before="$(wc -c < "$evidence")"
  check "$@"
  if [ -n "$state" ]; then
    echo "$commit$dirty" > "$state/$name.commit"
    tail -n +"$((rows_before + 1))" "$rows" > "$state/$name.row"; cp "$work/$name.log" "$state/$name.log" 2>/dev/null || true
    if tail -1 "$state/$name.row" | grep -q '| FAIL |'; then
      : > "$state/$name.fail"; tail -c +"$((evidence_before + 1))" "$evidence" > "$state/$name.ev"
    fi
  fi
}

if "$PY" -m black --version >/dev/null 2>&1 && "$PY" -m isort --version >/dev/null 2>&1 && "$PY" -m flake8 --version >/dev/null 2>&1; then
  rcheck lint "Lint come nella CI (flake8, black, isort)" bash -c "
    $PY -m flake8 YForum run_server.py run_client.py run_offline_gateway.py --count --select=E9,F63,F7,F82 &&
    $PY -m black --check -q YForum tests scripts tools run_server.py run_client.py run_offline_gateway.py &&
    $PY -m isort --check-only -q YForum tests scripts tools run_server.py run_client.py run_offline_gateway.py && echo 'lint passed'"
else
  echo "| Lint come nella CI (flake8, black, isort) | SALTATO | \`strumenti di lint non installati in questo ambiente\` |" >> "$rows"
fi
rcheck ported "Test portati dal riferimento (test_forum_memory_prompt_mode, test_high_affect_memory_callback, test_memory_language): modalità subtle_forum, high-affect (soglie e callback), solo segnale di voto, lingua" bash -c "$PY -m pytest -q -p no:cacheprovider -rs tests/test_forum_memory_prompt_mode.py tests/test_high_affect_memory_callback.py tests/test_memory_language.py"
rcheck service "Servizio di memoria e registro delle decisioni: politiche di scrittura (soglia di partenza a freddo, filtro dei testi da impalcatura, 422), recupero semantico con ripiego lessicale, decadimento, stati pending/ready/failed, agente LLM con memoria" bash -c "$PY -m pytest -q -p no:cacheprovider -rs tests/test_memory_service.py tests/test_llm_memory.py tests/test_llm_agent.py"
rcheck differential "Differenziale contro il server del riferimento: le 10 rotte /memory/* e /log/agent_decision (stati, corpi, righe scritte)" $PY -m pytest -q -p no:cacheprovider -rs tests/test_memory_differential.py
rcheck golden "Replay delle tracce d'oro delle rotte di F3, F4, F5, F8 e F9 (memoria e registro delle decisioni compresi)" $PY -m pytest -q -p no:cacheprovider -rs tests/test_golden_replay.py
rcheck scenario "Scenario di memoria scriptato (scripts/memory_scenario.py): richiami uguali a quelli del riferimento (stessi elementi, stesso ordine, punteggi entro 1e-9); recall italiano/inglese misurato" bash -c "$PY scripts/memory_scenario.py --reference --out '$work/scenario.json'"
rcheck scenario_tests "Test dello scenario (logica del criterio italiano >= 80% inglese con un fornitore che stia al posto del modello)" $PY -m pytest -q -p no:cacheprovider -rs tests/test_memory_scenario.py
rcheck hashes "G6 ancora vero: hash dei prompt resi uguali a quelli del riferimento (tests/golden/prompt_hashes.json)" $PY -m pytest -q -p no:cacheprovider tests/test_prompt_equivalence.py tests/test_prompt_render_equivalence.py -rs
rcheck ci_a "Test della CI, parte A (marker unit e integration)" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs \$(ls tests/test_[a-c]*.py)"
rcheck ci_b "Test della CI, parte B" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs \$(ls tests/test_[d-q]*.py | grep -v test_recsys_differential)"
rcheck ci_b2 "Test della CI, parte B2 (differenziale dei recommender a 100 utenti e variante Redis)" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs tests/test_recsys_differential.py -k '100_users or redis'"
rcheck ci_c "Test della CI, parte C" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs \$(ls tests/test_[r-z]*.py | grep -v test_recsys_differential)"
rcheck provenance "Provenienza (hash dei file copiati, tabella) e indipendenza" $PY -m pytest -q -p no:cacheprovider tests/test_provenance.py tests/test_independence.py -rs
rcheck hashes "G6 ancora vero: hash dei prompt resi uguali a quelli del riferimento (tests/golden/prompt_hashes.json)" $PY -m pytest -q -p no:cacheprovider tests/test_prompt_equivalence.py tests/test_prompt_render_equivalence.py -rs
rcheck provenance "Provenienza (hash dei file copiati, tabella) e indipendenza" $PY -m pytest -q -p no:cacheprovider tests/test_provenance.py tests/test_independence.py -rs
rcheck pilot_yf "Pilota YForum (stub): 100 agenti LLM x 3 giorni con memoria, affetto proattivo e registro delle decisioni accesi (come nel riferimento), nessuna azione rifiutata" bash -c "while [ ! -f '$runs/pilot_yf/result.json' ]; do $PY scripts/f5_run.py run --out '$runs/pilot_yf' --agents 100 --days 3 --clients 1 --seed 1 --segment-days 1 --timeout '$day_timeout' --llm-model stubmodel --llm-backend stub || exit 1; done; $PY scripts/f5_run.py status --out '$runs/pilot_yf' | $PY -c \"import json,sys; d=json.load(sys.stdin); r=sum(s['actions_rejected'] for s in d['segments']); print('segments:', len(d['segments']), 'rejected:', r); sys.exit(1 if r else 0)\""
rcheck pilot_check "Tabelle di memoria del pilota: eventi, elementi e schede validi, riferimenti esistenti, round interi, soglia di partenza a freddo" $PY scripts/memory_pilot_check.py --yforum-db "$runs/pilot_yf/database_server.db" --min-events 50
rcheck parity "parity_status: nessuna rotta di una fase chiusa e rossa" bash -c "$PY scripts/parity_status.py > '$work/parity_table.txt'; rc=\$?; echo \"\$(grep -c ' verde ' '$work/parity_table.txt') routes verde, \$(grep -c 'non ancora' '$work/parity_table.txt') non ancora\"; exit \$rc"
rcheck ray "Test su Ray (marker ray, un cluster alla volta): G1-G9" $PY -m pytest -q -p no:cacheprovider -m ray

echo "[orphans] checking..."
for _ in $(seq 1 60); do
  after="$(ray_pids)"; orphans=""
  for pid in $after; do case " $before " in *" $pid "*) ;; *) orphans="$orphans $pid" ;; esac; done
  [ -z "$orphans" ] && break
  sleep 1
done
if [ -z "$orphans" ]; then echo "| Nessun processo Ray orfano | PASS | \`0 nuovi processi\` |" >> "$rows"
else echo "| Nessun processo Ray orfano | FAIL | \`$orphans\` |" >> "$rows"; nogo=1; fi

f9_open_ids="$(grep '^| DV-' docs/parity/deviations.md | grep 'awaiting person\|in attesa della persona' | grep '(F9)' | grep -oE '^\| DV-[0-9]+' | sed 's/| //' | tr '\n' ' ')"
g7_state="$(grep -m1 -oE 'Esito di G7: \*\*[a-z ]+\*\*' docs/gates/G7-report.md 2>/dev/null | sed 's/.*\*\*\(.*\)\*\*/\1/')"
g8_state="$(grep -m1 -oE 'Esito di G8: \*\*[a-z ]+\*\*' docs/gates/G8-report.md 2>/dev/null | sed 's/.*\*\*\(.*\)\*\*/\1/')"
# the comparisons that could not run here: what they need and what the person runs
scenario_row() { "$PY" -c "
import json,sys
try:
    rows={c['name']:c for c in json.load(open('$work/scenario.json'))['checks']}
except Exception:
    rows={}
c=rows.get(sys.argv[1])
print((c['status'] + ': ' + c['detail']) if c else 'non eseguito')
" "$1"; }
real_row="$(scenario_row recall_it_vs_en_real_embeddings)"; real_status="${real_row%%:*}"
lex_row="$(scenario_row recall_it_vs_en_lexical)"; fake_row="$(scenario_row recall_it_vs_en_fake_embeddings)"
equiv_row="$(scenario_row equivalence_with_reference)"; equiv_status="${equiv_row%%:*}"
engine_skipped=0; grep -qi "yclient" "$work/ported.log" 2>/dev/null && grep -q "SKIPPED" "$work/ported.log" && engine_skipped=1
unrun=""
[ "$real_status" = pass ] || unrun="$unrun recall con il modello reale (Ollama + embeddinggemma): $real_status;"
[ "$equiv_status" = pass ] || unrun="$unrun equivalenza con il riferimento: $equiv_status;"
[ "$engine_skipped" -eq 0 ] || unrun="$unrun test di yclient_memory saltati (pacchetto assente);"
auto=PASS; [ "$nogo" -eq 0 ] || auto=FAIL
if [ "$auto" != PASS ]; then outcome="non superato"
elif [ -n "$f9_open_ids" ] || [ -n "$unrun" ]; then outcome="aperto"
else outcome="superato"; fi
crit() { grep "$1" "$rows" | grep -q '| PASS |' && echo soddisfatto || echo "NON soddisfatto"; }

if [ "$report" -eq 1 ]; then
  mkdir -p docs/gates
  {
    echo "# Rapporto del gate G9 (automatico)"
    echo
    echo "Esito di G9: **$outcome**. Controlli automatici: **$auto**. Fase F9: memoria degli agenti e registro delle decisioni. Commit \`$commit\`$dirty, $(date -u +%Y-%m-%d) (UTC)."
    echo
    echo "Generato da \`scripts/run_gate_tests.sh G9\`; non si modifica a mano. Regola: G9 è \"superato\" solo se ogni criterio è stato eseguito e soddisfatto e nessuna deviazione di F9 attende la persona; se una politica di scrittura cambia l'esito è \"non superato\"; con confronti non eseguiti o deviazioni in attesa l'esito resta \"aperto\"."
    echo
    echo "F9 è stata avviata su istruzione della persona (2026-11-05, \"passa a F9\") con G7 e G8 ancora aperti (G7: **${g7_state:-sconosciuto}**, G8: **${g8_state:-sconosciuto}**): G9 non cambia il loro stato."
    echo
    echo "## Controlli eseguiti"
    echo
    echo "| Controllo | Esito | Evidenza |"
    echo "|---|---|---|"
    cat "$rows"
    echo
    echo "## Criteri di G9, uno per uno"
    echo
    echo "| Criterio | Stato | Evidenza |"
    echo "|---|---|---|"
    echo "| Test portati passano (subtle_forum, high-affect con soglie e callback, solo segnale di voto, lingua) | $(crit 'Test portati') | \`tests/test_forum_memory_prompt_mode.py\`, \`tests/test_high_affect_memory_callback.py\`, \`tests/test_memory_language.py\` |"
    echo "| Politiche di scrittura conservate (soglia a freddo, filtro impalcature con 422, importanza) e di recupero (semantico con ripiego lessicale, decadimento per round, memory_brief) | $(crit 'Servizio di memoria') e $(crit 'Differenziale') | \`tests/test_memory_service.py\`, \`tests/test_memory_differential.py\` |"
    echo "| Le 10 rotte /memory/* e /log/agent_decision: replay d'oro, differenziale, righe in route_tests.csv | $(crit 'Replay delle tracce') e $(crit 'Differenziale') | \`docs/parity/route_tests.csv\` |"
    echo "| Scenario scriptato: richiami equivalenti al riferimento entro soglia (stessi elementi e ordine, punteggi 1e-9) | ${equiv_status:-non eseguito} | $equiv_row |"
    echo "| Recall in italiano almeno l'80% di quello in inglese **con il modello reale** | ${real_status:-non eseguito} | $real_row |"
    echo "| Recall italiano/inglese con il solo ripiego lessicale e col fornitore finto (informativi: non multilingui) | informativo | lessicale: $lex_row; finto: $fake_row |"
    echo "| Pilota con memoria accesa: nessuna azione rifiutata, tabelle valide | $(crit 'Pilota YForum') e $(crit 'Tabelle di memoria') | \`scripts/memory_pilot_check.py\` |"
    echo "| G6 ancora vero: hash dei prompt uguali a quelli del riferimento | $(crit 'G6 ancora vero') | \`tests/test_prompt_equivalence.py\` |"
    echo "| Nessuna deviazione di F9 in attesa | $([ -z "$f9_open_ids" ] && echo "nessuna in attesa" || echo "**in attesa della persona**") | ${f9_open_ids:-nessuna}: \`docs/parity/deviations.md\` |"
    echo
    echo "## Che cosa è stato eseguito e che cosa no"
    echo
    echo "- Eseguito qui: tutto ciò che è nella tabella dei controlli con esito PASS."
    echo "- Non eseguito o saltato:${unrun:- nulla}"
    echo "- Il fornitore finto (\`FakeEmbeddingProvider\`, parole raggruppate con una funzione hash) serve ai test e non è multilingue: con esso gira solo il confronto di ripiego lessicale (informativo); il criterio italiano >= 80% inglese si giudica soltanto con \`embeddinggemma\` reale."
    echo "- \`yclient_memory\` (dipendenza dichiarata, \`requirements-memory.txt\`) è usato, non copiato; senza di esso i test che lo richiedono sono SALTATI."
    echo
    echo "## Note"
    echo
    echo "- DV-6 (approvata) è chiusa da F9: la configurazione non rifiuta più memoria, affetto proattivo e registro delle decisioni; l'agente usa i metodi del riferimento con i suoi valori predefiniti (tutti e tre accesi; \`memory_prompt_mode\` subtle_forum nel file di esempio del riferimento). Con tutto acceso l'agente di YForum si comporta come quello del riferimento anche nella simulazione di baseline e nel pilota."
    echo "- Scritture della memoria e registro delle decisioni sono azioni del batch (\`MEMORY_WRITE\`, \`DECISION_LOG\`); le letture (\`/memory/search\`, \`get_context\`, \`community/get\`, \`events_recent\`) vanno sul collegamento. Una lettura nello stesso passo non vede le scritture dello stesso passo (DV-14)."
    echo "- Rollback per rotta: \`agents.memory_enabled\`, \`agents.decision_logging_enabled\`, \`agents.proactive_affect_enabled\` (client); lato server \`memory_reference_get_context_500\` (comportamento del riferimento di get_context) e \`memory_indexer\`."
    echo
    echo "## Avanzamento per fase e per rotta (\`scripts/parity_status.py\`)"
    echo
    echo '```'
    "$PY" scripts/parity_status.py 2>&1
    echo '```'
    if [ -s "$evidence" ]; then echo; echo "## Dettaglio dei fallimenti"; echo; sed "s#$repo#<repo>#g; s#$HOME#~#g; s#$work#<work>#g" "$evidence"; fi
    echo
    echo "## Come rieseguirlo (sul Mac della persona, con yclient_memory e Ollama)"
    echo
    echo '```bash'
    echo "git pull"
    echo "pip install -r requirements-memory.txt ollama   # yclient-memory e il client di Ollama"
    echo "ollama pull embeddinggemma                       # il modello degli embedding"
    echo "export YFORUM_REF_ROOT=<cartella con YServerReddit, YClientReddit e YSimulator>"
    echo "rm -rf /tmp/g9state"
    echo "YF_G9_LLM_URL=http://127.0.0.1:11434 YF_G9_STATE=/tmp/g9state scripts/run_gate_tests.sh G9"
    echo '```'
  } > docs/gates/G9-report.md
  echo "report: docs/gates/G9-report.md"
fi
echo "G9: $outcome"
[ "$outcome" = "superato" ] || [ "$outcome" = "aperto" ] && [ "$auto" = PASS ]
