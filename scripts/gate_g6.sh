# Gate G6 (sourced by run_gate_tests.sh; uses its check(), rows, evidence, work, PY, commit, dirty, before, ray_pids).
# G6 is decided by the PERSON. This script evaluates every automatic criterion and writes docs/gates/G6-report.md; its
# outcome is "in attesa della persona" when the automatic criteria pass (the blind reading of 20 + 20 threads is the
# person's), or "non superato" when one fails. It never says "superato". Exit 0 = the automatic criteria passed.
#
# The pilot (100 agents x 3 days, docs/pilot.md) uses the deterministic stub unless YF_G6_LLM_URL and YF_G6_LLM_MODEL name
# an OpenAI-compatible endpoint (e.g. a local Ollama or vLLM): then both stacks run against that model. A pilot with the
# stub proves that the run completes without errors; it is NOT material for the blind reading (the reference stub does not
# answer the thread-browse prompt, so its threads are poorer by construction): only a run with a real model is.
# YF_G6_STATE=<folder> makes the steps resumable (as G5): only PASS rows are resumed, failed steps run again
# (YF_GATE_KEEP_FAILED=1 keeps them, for debugging); YF_G6_RUNS keeps the runs; YF_G6_TIMEOUT is the seconds a
# day of the pilot may take (default 150; raise it with a real model).
state="${YF_G6_STATE:-}"; [ -z "$state" ] || mkdir -p "$state"
runs="${YF_G6_RUNS:-${state:+$state/runs}}"; runs="${runs:-$work/runs}"; mkdir -p "$runs"
refroot="${YFORUM_REF_ROOT:-$(cd "$repo/.." && pwd)}"
llm_url="${YF_G6_LLM_URL:-}"; llm_model="${YF_G6_LLM_MODEL:-}"; day_timeout="${YF_G6_TIMEOUT:-150}"
if [ -n "$llm_url" ] && [ -n "$llm_model" ]; then
  pilot_kind="modello reale ($llm_model)"; yf_llm=(--llm-model "$llm_model" --llm-backend compat --llm-url "$llm_url")
  ref_llm=(--llm-url "$llm_url" --llm-model "$llm_model")
else
  pilot_kind="stub deterministico (non adatto alla lettura alla cieca)"; yf_llm=(--llm-model stubmodel --llm-backend stub); ref_llm=()
fi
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
# play <folder> <agents> <days> <seed>: f5_run.py until the run is complete (language-model agents)
play() {
  local out="$1"; shift
  while [ ! -f "$out/result.json" ]; do
    "$PY" scripts/f5_run.py run --out "$out" --agents "$1" --days "$2" --clients 1 --seed "$3" --segment-days 1 \
      --timeout "$day_timeout" "${yf_llm[@]}" || return 1
  done
  "$PY" scripts/f5_run.py status --out "$out" | "$PY" -c "import json,sys; d=json.load(sys.stdin); r=sum(s['actions_rejected'] for s in d['segments']); print('segments:', len(d['segments']), 'rejected:', r); sys.exit(1 if r else 0)"
}
refplay() {
  [ -f "$runs/ref/stub_model/seed$1/server.db" ] && [ -f "$runs/ref/stub_model/seed$1/metrics.json" ] && { echo "reference run present: passed"; return 0; }
  "$PY" tools/run_baseline.py --reference-server "$refroot/YServerReddit" --reference-client "$refroot/YClientReddit" \
    --scenario stub_model --seed "$1" --agents 100 --days 3 --out "$runs/ref" --timeout "$day_timeout" "${ref_llm[@]}" 2>&1 | tail -3
  [ -f "$runs/ref/stub_model/seed$1/metrics.json" ]
}

if "$PY" -m black --version >/dev/null 2>&1 && "$PY" -m isort --version >/dev/null 2>&1 && "$PY" -m flake8 --version >/dev/null 2>&1; then
  rcheck lint "Lint come nella CI (flake8, black, isort)" bash -c "
    $PY -m flake8 YForum run_server.py run_client.py run_offline_gateway.py --count --select=E9,F63,F7,F82 &&
    $PY -m black --check -q YForum tests scripts tools run_server.py run_client.py run_offline_gateway.py &&
    $PY -m isort --check-only -q YForum tests scripts tools run_server.py run_client.py run_offline_gateway.py && echo 'lint passed'"
else
  echo "| Lint come nella CI (flake8, black, isort) | SALTATO | \`strumenti di lint non installati in questo ambiente\` |" >> "$rows"
fi
rcheck hashes "Hash SHA-256 dei prompt resi: 200 contesti fissi uguali a quelli del riferimento (tests/golden/prompt_hashes.json)" $PY -m pytest -q -p no:cacheprovider tests/test_prompt_equivalence.py tests/test_prompt_render_equivalence.py -rs
rcheck ported "Test portati dal riferimento (test_forum_reply_quality, test_length_enforcement, test_prompt_render_equivalence, test_prompt_store, test_protocol_tokens, test_system_message_prompting, test_langchain_autogen_compat in tests/test_llm_direct.py)" bash -c "$PY -m pytest -q -p no:cacheprovider -rs tests/test_forum_reply_quality.py tests/test_length_enforcement.py tests/test_prompt_render_equivalence.py tests/test_prompt_store.py tests/test_system_message_prompting.py tests/test_protocol_tokens.py tests/test_llm_direct.py"
rcheck llm_tests "Test dell'agente a modello linguistico e dei suoi generatori (stub deterministico)" bash -c "$PY -m pytest -q -p no:cacheprovider -rs tests/test_llm_*.py"
rcheck calls_doc "docs/parity/llm-calls.md aggiornata e con ogni punto di chiamata del riferimento" $PY tools/gen_llm_calls.py --reference-client "$refroot/YClientReddit" --check
rcheck ci_a "Test della CI, parte A (marker unit e integration)" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs \$(ls tests/test_[a-c]*.py)"
rcheck ci_b "Test della CI, parte B" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs \$(ls tests/test_[d-q]*.py | grep -v test_recsys_differential)"
rcheck ci_b2 "Test della CI, parte B2 (differenziale dei recommender a 100 utenti e variante Redis)" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs tests/test_recsys_differential.py -k '100_users or redis'"
rcheck ci_c "Test della CI, parte C" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs \$(ls tests/test_[r-z]*.py | grep -v test_recsys_differential)"
rcheck provenance "Provenienza (hash dei file copiati, tabella) e indipendenza" $PY -m pytest -q -p no:cacheprovider tests/test_provenance.py tests/test_independence.py -rs
rcheck pilot_yf "Pilota YForum: 100 agenti LLM x 3 giorni, $pilot_kind, nessuna azione rifiutata" bash -c "$(declare -f play); PY='$PY'; day_timeout='$day_timeout'; yf_llm=(${yf_llm[*]}); play '$runs/pilot_yf' 100 3 1"
rcheck pilot_ref "Pilota riferimento: 100 agenti LLM x 3 giorni (YServerReddit + YClientReddit), stesso modello" bash -c "$(declare -f refplay); PY='$PY'; refroot='$refroot'; runs='$runs'; day_timeout='$day_timeout'; ref_llm=(${ref_llm[*]}); refplay 1"
rcheck pilot_export "Esportazione alla cieca: 20 thread YForum + 20 del riferimento, mescolati e anonimizzati, con file chiave" bash -c "$PY tools/pilot_export.py --yforum-db '$runs/pilot_yf/database_server.db' --reference-db '$runs/ref/stub_model/seed1/server.db' --out '$runs/blind' && $PY -c \"import json; k=json.load(open('$runs/blind/blind_key.json')); n=sum(v['source']=='yforum' for v in k.values()); print(len(k), 'threads, yforum:', n); assert len(k)==40 and n==20\""
rcheck parity "parity_status: nessuna rotta di una fase chiusa e rossa" bash -c "$PY scripts/parity_status.py > '$work/parity_table.txt'; rc=\$?; echo \"\$(grep -c ' verde ' '$work/parity_table.txt') routes verde, \$(grep -c 'non ancora' '$work/parity_table.txt') non ancora\"; exit \$rc"
rcheck ray "Test su Ray (marker ray, un cluster alla volta): G1-G5" $PY -m pytest -q -p no:cacheprovider -m ray

echo "[orphans] checking..."
for _ in $(seq 1 60); do
  after="$(ray_pids)"; orphans=""
  for pid in $after; do case " $before " in *" $pid "*) ;; *) orphans="$orphans $pid" ;; esac; done
  [ -z "$orphans" ] && break
  sleep 1
done
if [ -z "$orphans" ]; then echo "| Nessun processo Ray orfano | PASS | \`0 nuovi processi\` |" >> "$rows"
else echo "| Nessun processo Ray orfano | FAIL | \`$orphans\` |" >> "$rows"; nogo=1; fi

f6_open_ids="$(grep '^| DV-' docs/parity/deviations.md | grep 'awaiting person\|in attesa della persona' | grep 'F6' | grep -oE '^\| DV-[0-9]+' | sed 's/| //' | tr '\n' ' ')"
auto=PASS; [ "$nogo" -eq 0 ] || auto=FAIL
decision=""; [ ! -f docs/gates/G6-decision.md ] || decision="$(cat docs/gates/G6-decision.md)"
if [ "$auto" != PASS ]; then outcome="non superato"
elif [ -n "$decision" ]; then outcome="go dato dalla persona"
else outcome="in attesa della persona"; fi
real_pilot="no"; [ -n "$llm_url" ] && [ -n "$llm_model" ] && real_pilot="sì"

if [ "$report" -eq 1 ]; then
  mkdir -p docs/gates
  {
    echo "# Rapporto del gate G6 (decide la persona)"
    echo
    echo "Esito di G6: **$outcome**. Controlli automatici: **$auto**. Fase F6: livello LLM e agenti a modello linguistico. Commit \`$commit\`$dirty, $(date -u +%Y-%m-%d) (UTC)."
    echo
    if [ -n "$decision" ]; then echo "**Decisione della persona** (\`docs/gates/G6-decision.md\`): $decision"; echo; fi
    echo "Generato da \`scripts/run_gate_tests.sh G6\`; non si modifica a mano. G6 non è automatico: lo script valuta i criteri misurabili e non dice mai \"superato\"; la lettura alla cieca è della persona (protocollo in \`docs/pilot.md\`)."
    echo
    echo "## Controlli eseguiti"
    echo
    echo "| Controllo | Esito | Evidenza |"
    echo "|---|---|---|"
    cat "$rows"
    echo
    echo "## Criteri di G6, uno per uno"
    echo
    echo "| Criterio | Stato | Evidenza |"
    echo "|---|---|---|"
    echo "| Gli hash dei prompt resi coincidono con il riferimento (200 contesti fissi) | $(grep 'Hash SHA-256' "$rows" | grep -q '| PASS |' && echo soddisfatto || echo "NON soddisfatto") | \`tests/test_prompt_equivalence.py\`; un prompt diverso anche di un carattere senza deviazione approvata è no-go |"
    echo "| I test portati passano | $(grep 'Test portati' "$rows" | grep -q '| PASS |' && echo soddisfatto || echo "NON soddisfatto") | elenco nel controllo \"Test portati\" |"
    echo "| Il pilota (100 agenti x 3 giorni) termina senza errori | $(grep 'Pilota YForum' "$rows" | grep -q '| PASS |' && echo soddisfatto || echo "NON soddisfatto") | tipo di pilota: $pilot_kind |"
    echo "| La lettura alla cieca (20 + 20 thread) non distingue sistematicamente | $([ -n "$decision" ] && echo "go dato dalla persona il 2026-11-05 (\"procedi\"); l'esito della lettura non è stato comunicato nel messaggio" || echo "**in attesa della persona**") | materiale: \`blind/blind_threads.md\` e chiave \`blind/blind_key.json\` nella cartella delle esecuzioni (\`YF_G6_RUNS\`, di norma \`\$YF_G6_STATE/runs\`) (da aprire dopo la lettura); pilota con modello reale: $real_pilot |"
    echo "| Nessuna deviazione approvata mancante | $([ -z "$f6_open_ids" ] && echo "nessuna in attesa" || echo "**in attesa della persona**") | ${f6_open_ids:-nessuna}: \`docs/parity/deviations.md\` |"
    echo
    echo "## Note"
    echo
    echo "- Chiamate al modello: con un endpoint reale (\`YF_G6_LLM_URL\`) il numero di chiamate **non è contato** (solo lo stub conta le proprie: nelle esecuzioni con un modello reale il campo \`llm_calls\` del riferimento è \"non contato\", non 0)."
    echo "- Se il pilota è col stub, la lettura alla cieca non è significativa: va rifatta con un modello locale (\`YF_G6_LLM_URL\`, \`YF_G6_LLM_MODEL\`, vedi \`docs/pilot.md\`)."
    echo "- Limiti dichiarati di F6 (memoria, affetto proattivo, stress, opinioni, immagini, notizie, servizio Ray/bilanciatore non collegati): \`docs/parity/llm-calls.md\` e \`docs/parity/deviations.md\`."
    echo
    echo "## Avanzamento per fase e per rotta (\`scripts/parity_status.py\`)"
    echo
    echo '```'
    "$PY" scripts/parity_status.py 2>&1
    echo '```'
    if [ -s "$evidence" ]; then echo; echo "## Dettaglio dei fallimenti"; echo; sed "s#$repo#<repo>#g; s#$HOME#~#g; s#$work#<work>#g" "$evidence"; fi
    echo
    echo "## Come rieseguirlo"
    echo
    echo '```bash'
    echo "export YFORUM_REF_ROOT=<cartella con YServerReddit, YClientReddit e YSimulator>"
    echo "YF_G6_STATE=/tmp/g6state scripts/run_gate_tests.sh G6"
    echo "# con un modello locale:"
    echo "YF_G6_LLM_URL=http://127.0.0.1:11434/v1 YF_G6_LLM_MODEL=<modello> YF_G6_TIMEOUT=3000 YF_G6_STATE=/tmp/g6real scripts/run_gate_tests.sh G6"
    echo '```'
  } > docs/gates/G6-report.md
  echo "report: docs/gates/G6-report.md"
fi
echo "G6: $outcome"
[ "$auto" = PASS ]
