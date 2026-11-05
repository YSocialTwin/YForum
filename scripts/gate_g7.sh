# Gate G7 (sourced by run_gate_tests.sh; uses its check(), rows, evidence, work, PY, commit, dirty, before, ray_pids).
# G7 is AUTOMATIC. "superato" only when scripts/annotation_parity.py was EXECUTED with every optional package installed
# (detoxify, torch: the toxicity model is then compared too), reports 0 differences, and the ported tests pass. When
# detoxify or torch is missing the toxicity-model comparison is SKIPPED and the outcome is "aperto" (never "superato"):
# the report says what to run on a machine that has them. A comparison that could not run (exit 3) is "non superato".
# Rollback per function: every annotation (sentiment, toxicity, hashtags, mentions, emotions, topics) is an independent
# flag/module, see docs/parity/annotations.md. YF_G7_STATE=<folder> makes the steps resumable (only PASS rows, as G5/G6);
# the parity comparison always runs again (it is the criterion).
state="${YF_G7_STATE:-}"; [ -z "$state" ] || mkdir -p "$state"
runs="${YF_G7_RUNS:-${state:+$state/runs}}"; runs="${runs:-$work/runs}"; mkdir -p "$runs"
refroot="${YFORUM_REF_ROOT:-$(cd "$repo/.." && pwd)}"
day_timeout="${YF_G7_TIMEOUT:-150}"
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
rcheck ported "Test portati dal riferimento (test_toxicity_runtime, test_hashtag_normalization, test_one_topic_per_post, test_weighted_topic_selection, test_image_annotation_regressions)" bash -c "$PY -m pytest -q -p no:cacheprovider -rs tests/test_toxicity_runtime.py tests/test_hashtag_normalization.py tests/test_one_topic_per_post.py tests/test_weighted_topic_selection.py tests/test_image_annotation_regressions.py"
rcheck differential "Differenziale di /get_sentiment e delle righe di annotazione (riferimento e YForum, stessi input)" $PY -m pytest -q -p no:cacheprovider -rs tests/test_annotation_differential.py tests/test_annotation_parity.py
rcheck ci_a "Test della CI, parte A (marker unit e integration)" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs \$(ls tests/test_[a-c]*.py)"
rcheck ci_b "Test della CI, parte B" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs \$(ls tests/test_[d-q]*.py | grep -v test_recsys_differential)"
rcheck ci_b2 "Test della CI, parte B2 (differenziale dei recommender a 100 utenti e variante Redis)" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs tests/test_recsys_differential.py -k '100_users or redis'"
rcheck ci_c "Test della CI, parte C" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs \$(ls tests/test_[r-z]*.py | grep -v test_recsys_differential)"
rcheck provenance "Provenienza (hash dei file copiati, tabella) e indipendenza" $PY -m pytest -q -p no:cacheprovider tests/test_provenance.py tests/test_independence.py -rs

# the criterion: the comparison on the fixed corpus (not resumed: it always runs). exit 0 all executed, 2 some SKIPPED, 1 differences, 3 not executed
parity_rc="$work/parity.rc"; parity_json="$work/parity.json"; parity_md="$work/parity.md"
check parity_run "annotation_parity: confronto sul corpus fisso (>= 200 testi EN/IT), 0 differenze nei controlli eseguiti" bash -c "$PY scripts/annotation_parity.py --reference-root '$refroot/YServerReddit' --json '$parity_json' --md '$parity_md'; rc=\$?; echo \$rc > '$parity_rc'; [ \$rc -eq 0 ] || [ \$rc -eq 2 ]"
parity_code="$(cat "$parity_rc" 2>/dev/null || echo 3)"
rcheck pilot_yf "Pilota YForum (stub): 100 agenti x 3 giorni con le annotazioni accese, nessuna azione rifiutata" bash -c "while [ ! -f '$runs/pilot_yf/result.json' ]; do $PY scripts/f5_run.py run --out '$runs/pilot_yf' --agents 100 --days 3 --clients 1 --seed 1 --segment-days 1 --timeout '$day_timeout' --llm-model stubmodel --llm-backend stub --annotations --client-emotions || exit 1; done; $PY scripts/f5_run.py status --out '$runs/pilot_yf' | $PY -c \"import json,sys; d=json.load(sys.stdin); r=sum(s['actions_rejected'] for s in d['segments']); print('segments:', len(d['segments']), 'rejected:', r); sys.exit(1 if r else 0)\""
rcheck pilot_ref "Pilota riferimento (stub, sentiment acceso): 100 agenti x 3 giorni" bash -c "[ -f '$runs/ref/stub_model/seed1/server.db' ] && [ -f '$runs/ref/stub_model/seed1/metrics.json' ] || $PY tools/run_baseline.py --reference-server '$refroot/YServerReddit' --reference-client '$refroot/YClientReddit' --scenario stub_model --seed 1 --agents 100 --days 3 --out '$runs/ref' --timeout '$day_timeout' 2>&1 | tail -3; [ -f '$runs/ref/stub_model/seed1/metrics.json' ]"
rcheck pilot_check "Vincoli delle tabelle di annotazione uguali nei due pilota (12 vincoli, 0 violazioni in entrambi)" $PY scripts/annotation_pilot_check.py --yforum-db "$runs/pilot_yf/database_server.db" --reference-db "$runs/ref/stub_model/seed1/server.db"
rcheck parity "parity_status: nessuna rotta di una fase chiusa e rossa (/get_sentiment inclusa)" bash -c "$PY scripts/parity_status.py > '$work/parity_table.txt'; rc=\$?; echo \"\$(grep -c ' verde ' '$work/parity_table.txt') routes verde, \$(grep -c 'non ancora' '$work/parity_table.txt') non ancora\"; exit \$rc"
rcheck ray "Test su Ray (marker ray, un cluster alla volta): G1-G6" $PY -m pytest -q -p no:cacheprovider -m ray

echo "[orphans] checking..."
for _ in $(seq 1 60); do
  after="$(ray_pids)"; orphans=""
  for pid in $after; do case " $before " in *" $pid "*) ;; *) orphans="$orphans $pid" ;; esac; done
  [ -z "$orphans" ] && break
  sleep 1
done
if [ -z "$orphans" ]; then echo "| Nessun processo Ray orfano | PASS | \`0 nuovi processi\` |" >> "$rows"
else echo "| Nessun processo Ray orfano | FAIL | \`$orphans\` |" >> "$rows"; nogo=1; fi

f7_open_ids="$(grep '^| DV-' docs/parity/deviations.md | grep 'awaiting person\|in attesa della persona' | grep 'F7' | grep -oE '^\| DV-[0-9]+' | sed 's/| //' | tr '\n' ' ')"
auto=PASS; [ "$nogo" -eq 0 ] || auto=FAIL
skipped="$("$PY" -c "import json; print(', '.join(json.load(open('$parity_json'))['skipped']))" 2>/dev/null || true)"
if [ "$auto" != PASS ] || [ "$parity_code" = 1 ] || [ "$parity_code" = 3 ]; then outcome="non superato"
elif [ "$parity_code" = 2 ] || [ -n "$f7_open_ids" ]; then outcome="aperto"
else outcome="superato"; fi
case "$parity_code" in
  0) parity_state="soddisfatto: eseguito con i pacchetti opzionali, 0 differenze" ;;
  2) parity_state="**NON soddisfatto: controlli SALTATI ($skipped)**; 0 differenze negli altri" ;;
  1) parity_state="**NON soddisfatto: ci sono differenze**" ;;
  *) parity_state="**NON soddisfatto: il confronto non è stato eseguito**" ;;
esac

if [ "$report" -eq 1 ]; then
  mkdir -p docs/gates
  {
    echo "# Rapporto del gate G7 (automatico)"
    echo
    echo "Esito di G7: **$outcome**. Controlli automatici: **$auto**. Confronto delle annotazioni (\`annotation_parity\`, codice $parity_code): $parity_state. Fase F7: annotazioni. Commit \`$commit\`$dirty, $(date -u +%Y-%m-%d) (UTC)."
    echo
    echo "Generato da \`scripts/run_gate_tests.sh G7\`; non si modifica a mano. Regola: G7 è \"superato\" solo se \`annotation_parity\` è stato ESEGUITO con detoxify e torch installati, con 0 differenze, e i test portati passano. Se un pacchetto opzionale manca, la parte tossicità è SALTATA e l'esito resta \"aperto\"; se il confronto non è stato eseguito l'esito è \"non superato\"."
    echo
    echo "## Controlli eseguiti"
    echo
    echo "| Controllo | Esito | Evidenza |"
    echo "|---|---|---|"
    cat "$rows"
    echo
    echo "## Confronto con il riferimento (\`scripts/annotation_parity.py\`)"
    echo
    cat "$parity_md" 2>/dev/null || echo "_il confronto non è stato eseguito_"
    echo
    echo "## Criteri di G7, uno per uno"
    echo
    echo "| Criterio | Stato | Evidenza |"
    echo "|---|---|---|"
    echo "| annotation_parity: 0 differenze su un corpus fisso di almeno 200 testi EN/IT, eseguito con i pacchetti opzionali | $parity_state | \`scripts/annotation_parity.py\`, corpus \`tests/golden/annotation_corpus.json\` |"
    echo "| I test portati passano | $(grep 'Test portati' "$rows" | grep -q '| PASS |' && echo soddisfatto || echo "NON soddisfatto") | elenco nel controllo \"Test portati\" |"
    echo "| /get_sentiment: replay e differenziale | $(grep 'Differenziale di' "$rows" | grep -q '| PASS |' && echo soddisfatto || echo "NON soddisfatto") | \`tests/test_annotation_differential.py\`, \`docs/parity/route_tests.csv\` |"
    echo "| Le tabelle di annotazione si riempiono con gli stessi vincoli del riferimento (pilota stub) | $(grep 'Vincoli delle tabelle' "$rows" | grep -q '| PASS |' && echo soddisfatto || echo "NON soddisfatto") | \`scripts/annotation_pilot_check.py\` |"
    echo "| Nessuna deviazione di F7 in attesa | $([ -z "$f7_open_ids" ] && echo "nessuna in attesa" || echo "**in attesa della persona**") | ${f7_open_ids:-nessuna}: \`docs/parity/deviations.md\` |"
    echo
    if [ "$parity_code" = 2 ]; then
      echo "## Cosa eseguire per chiudere G7"
      echo
      echo "Mancano pacchetti opzionali ($skipped). Su una macchina che li ha (il Mac della persona), con l'ambiente Python del progetto:"
      echo
      echo '```bash'
      echo "$PY -m pip install -r requirements-annotation.txt   # detoxify (porta torch); una tantum, scarica il modello"
      echo "export YFORUM_REF_ROOT=<cartella con YServerReddit, YClientReddit e YSimulator>"
      echo "PYTHON=<ambiente con detoxify> YF_G7_STATE=/tmp/g7state scripts/run_gate_tests.sh G7"
      echo '```'
      echo
      echo "Con detoxify e torch presenti il confronto \`toxicity_model\` viene ESEGUITO; se dà 0 differenze, G7 risulta \"superato\"."
      echo
    fi
    echo "## Note"
    echo
    echo "- Tossicità: nel riferimento, con il modello mancante o in errore, il testo non riceve righe e la richiesta non fallisce; YForum fa lo stesso (controllo \`toxicity_fallback\`)."
    echo "- Servizio di annotazione: pool di thread con coda limitata, scritture in ordine di sottomissione, svuotato prima del barrier di round (decisione Q-38 in \`docs/decisions.md\`, deviazione dalla dicitura \"attori\")."
    echo "- Rollback per funzione: ogni annotazione ha il suo flag (\`sentiment_annotation\`, \`toxicity_annotation\`, \`emotion_annotation\`, \`annotation_workers\`); mappa in \`docs/parity/annotations.md\`."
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
    echo "YF_G7_STATE=/tmp/g7state scripts/run_gate_tests.sh G7"
    echo '```'
  } > docs/gates/G7-report.md
  echo "report: docs/gates/G7-report.md"
fi
echo "G7: $outcome"
[ "$outcome" = "superato" ] || [ "$outcome" = "aperto" ] && [ "$auto" = PASS ]
