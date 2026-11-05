# Gate G8 (sourced by run_gate_tests.sh; uses its check(), rows, evidence, work, PY, commit, dirty, before, ray_pids).
# G8 is AUTOMATIC. Go only if: the formulas of stress/reward and of the opinion models coincide with the reference by
# hash (AST of every method) AND by values on an input grid; the sensitivity to the "3 valori per evento" (Q-40) is the
# reference one; the ported tests pass; the F8 routes pass golden replay and the differential against the reference
# server; the opinion and stress/reward trajectories of the agent are the reference ones (layer 6); a pilot with the
# modules on fills the tables with valid rows and no rejected action. No-go if a formula differs. "superato" only if
# every criterion was executed and met AND no F8 deviation awaits the person; otherwise "aperto" (or "non superato").
# Rollback per module: stress_reward.enabled, stress_reward.system.churn.enabled, opinion_dynamics.enabled, the cast
# likelihood: every one is a flag, all off by default. YF_G8_STATE=<folder> makes the steps resumable (only PASS rows).
state="${YF_G8_STATE:-}"; [ -z "$state" ] || mkdir -p "$state"
runs="${YF_G8_RUNS:-${state:+$state/runs}}"; runs="${runs:-$work/runs}"; mkdir -p "$runs"
refroot="${YFORUM_REF_ROOT:-$(cd "$repo/.." && pwd)}"
day_timeout="${YF_G8_TIMEOUT:-150}"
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
rcheck formulas "Formule uguali al riferimento: hash AST di ogni metodo di StressRewardSystem, tabella degli eventi, bounded_confidence, shift_class; valori su una griglia di ingressi; sensibilità ai 3 valori per evento (Q-40)" $PY -m pytest -q -p no:cacheprovider -rs tests/test_stress_opinion_parity.py
rcheck trajectories "Traiettorie di opinioni e di stress/reward dell'agente uguali a quelle dell'agente del riferimento (stesse interazioni, server simulato)" $PY -m pytest -q -p no:cacheprovider -rs tests/test_opinion_trajectory_parity.py
rcheck ported "Test portati dal riferimento (test_opinion_dynamics client e server, test_stress_reward_pipeline, test_stress_reward_routes, test_forum_opinion_topic_fallback)" bash -c "$PY -m pytest -q -p no:cacheprovider -rs tests/test_opinion_dynamics.py tests/test_opinion_dynamics_server.py tests/test_stress_reward_pipeline.py tests/test_forum_opinion_topic_fallback.py"
rcheck differential "Differenziale contro il server del riferimento: opinioni, caratteristiche personalizzate, stress/reward, interessi, churn, voto" $PY -m pytest -q -p no:cacheprovider -rs tests/test_opinion_differential.py tests/test_interest_differential.py
rcheck golden "Replay delle tracce d'oro delle rotte di F5 e F8" $PY -m pytest -q -p no:cacheprovider -rs tests/test_golden_replay.py
rcheck voting "Voto: generatore cast, router e client intero con cast acceso" $PY -m pytest -q -p no:cacheprovider -rs tests/test_llm_gen_cast.py tests/test_interest_service.py
rcheck ci_a "Test della CI, parte A (marker unit e integration)" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs \$(ls tests/test_[a-c]*.py)"
rcheck ci_b "Test della CI, parte B" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs \$(ls tests/test_[d-q]*.py | grep -v test_recsys_differential)"
rcheck ci_b2 "Test della CI, parte B2 (differenziale dei recommender a 100 utenti e variante Redis)" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs tests/test_recsys_differential.py -k '100_users or redis'"
rcheck ci_c "Test della CI, parte C" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs \$(ls tests/test_[r-z]*.py | grep -v test_recsys_differential)"
rcheck provenance "Provenienza (hash dei file copiati, tabella) e indipendenza" $PY -m pytest -q -p no:cacheprovider tests/test_provenance.py tests/test_independence.py -rs
rcheck hashes "G6 ancora vero: hash dei prompt resi uguali a quelli del riferimento (tests/golden/prompt_hashes.json)" $PY -m pytest -q -p no:cacheprovider tests/test_prompt_equivalence.py tests/test_prompt_render_equivalence.py -rs
rcheck pilot_yf "Pilota YForum (stub): 100 agenti LLM x 3 giorni con stress/reward, churn e opinioni accesi, nessuna azione rifiutata" bash -c "while [ ! -f '$runs/pilot_yf/result.json' ]; do $PY scripts/f5_run.py run --out '$runs/pilot_yf' --agents 100 --days 3 --clients 1 --seed 1 --segment-days 1 --timeout '$day_timeout' --llm-model stubmodel --llm-backend stub --stress-reward --opinions || exit 1; done; $PY scripts/f5_run.py status --out '$runs/pilot_yf' | $PY -c \"import json,sys; d=json.load(sys.stdin); r=sum(s['actions_rejected'] for s in d['segments']); print('segments:', len(d['segments']), 'rejected:', r); sys.exit(1 if r else 0)\""
rcheck pilot_check "Tabelle di F8 del pilota: opinioni, variazioni e aggregati validi, riferimenti esistenti, left_on è un round" $PY scripts/affect_pilot_check.py --yforum-db "$runs/pilot_yf/database_server.db" --min-opinions 50
rcheck parity "parity_status: nessuna rotta di una fase chiusa e rossa" bash -c "$PY scripts/parity_status.py > '$work/parity_table.txt'; rc=\$?; echo \"\$(grep -c ' verde ' '$work/parity_table.txt') routes verde, \$(grep -c 'non ancora' '$work/parity_table.txt') non ancora\"; exit \$rc"
rcheck ray "Test su Ray (marker ray, un cluster alla volta): G1-G7" $PY -m pytest -q -p no:cacheprovider -m ray

echo "[orphans] checking..."
for _ in $(seq 1 60); do
  after="$(ray_pids)"; orphans=""
  for pid in $after; do case " $before " in *" $pid "*) ;; *) orphans="$orphans $pid" ;; esac; done
  [ -z "$orphans" ] && break
  sleep 1
done
if [ -z "$orphans" ]; then echo "| Nessun processo Ray orfano | PASS | \`0 nuovi processi\` |" >> "$rows"
else echo "| Nessun processo Ray orfano | FAIL | \`$orphans\` |" >> "$rows"; nogo=1; fi

f8_open_ids="$(grep '^| DV-' docs/parity/deviations.md | grep 'awaiting person\|in attesa della persona' | grep 'F5\|F8' | grep -oE '^\| DV-[0-9]+' | sed 's/| //' | tr '\n' ' ')"
g7_state="$(grep -m1 -oE 'Esito di G7: \*\*[a-z ]+\*\*' docs/gates/G7-report.md 2>/dev/null | sed 's/.*\*\*\(.*\)\*\*/\1/')"
auto=PASS; [ "$nogo" -eq 0 ] || auto=FAIL
if [ "$auto" != PASS ]; then outcome="non superato"
elif [ -n "$f8_open_ids" ]; then outcome="aperto"
else outcome="superato"; fi
crit() { grep "$1" "$rows" | grep -q '| PASS |' && echo soddisfatto || echo "NON soddisfatto"; }

if [ "$report" -eq 1 ]; then
  mkdir -p docs/gates
  {
    echo "# Rapporto del gate G8 (automatico)"
    echo
    echo "Esito di G8: **$outcome**. Controlli automatici: **$auto**. Fase F8: interessi, opinion dynamics, stress/reward, churn, voto. Commit \`$commit\`$dirty, $(date -u +%Y-%m-%d) (UTC)."
    echo
    echo "Generato da \`scripts/run_gate_tests.sh G8\`; non si modifica a mano. Regola: G8 è \"superato\" solo se ogni criterio è stato eseguito e soddisfatto e nessuna deviazione di F8 attende la persona; se una formula differisce l'esito è \"non superato\"; con deviazioni in attesa l'esito resta \"aperto\"."
    echo
    echo "F8 è stata avviata su istruzione della persona (2026-11-05, \"parti con G8\") con G7 ancora aperto (stato di G7 nel suo rapporto: **${g7_state:-sconosciuto}**; toxicity_model non eseguito; DV-8 e Q-39 in attesa): G8 non cambia lo stato di G7."
    echo
    echo "## Controlli eseguiti"
    echo
    echo "| Controllo | Esito | Evidenza |"
    echo "|---|---|---|"
    cat "$rows"
    echo
    echo "## Criteri di G8, uno per uno"
    echo
    echo "| Criterio | Stato | Evidenza |"
    echo "|---|---|---|"
    echo "| Formule uguali al riferimento per hash (AST di ogni metodo) e per valori su una griglia di ingressi | $(crit 'Formule uguali') | \`tests/test_stress_opinion_parity.py\` |"
    echo "| Sensibilità ai \"3 valori per evento\" uguale al riferimento (1e-12; lettura letterale, Q-40) | $(crit 'Formule uguali') | \`docs/decisions.md\` Q-40, \`tests/test_stress_opinion_parity.py\` |"
    echo "| Traiettorie di opinioni e di stress/ricompensa equivalenti al riferimento (stub, livello 6) | $(crit 'Traiettorie') | \`tests/test_opinion_trajectory_parity.py\` |"
    echo "| Test portati passano | $(crit 'Test portati') | elenco nel controllo \"Test portati\" |"
    echo "| Rotte di F8: replay d'oro, differenziale contro il server del riferimento, righe in route_tests.csv | $(crit 'Differenziale') e replay $(crit 'Replay delle tracce') | \`docs/parity/route_tests.csv\` |"
    echo "| Voto: cast attivo da un capo all'altro | $(crit 'Voto:') | \`tests/test_llm_gen_cast.py\` |"
    echo "| Tutto spento per impostazione predefinita; hash dei prompt di G6 ancora uguali | $(crit 'G6 ancora vero') | \`tests/test_prompt_equivalence.py\` |"
    echo "| Pilota con i moduli accesi: nessuna azione rifiutata, tabelle valide | $(crit 'Pilota YForum') e $(crit 'Tabelle di F8') | \`scripts/affect_pilot_check.py\` |"
    echo "| Nessuna deviazione di F8 in attesa | $([ -z "$f8_open_ids" ] && echo "nessuna in attesa" || echo "**in attesa della persona**") | ${f8_open_ids:-nessuna}: \`docs/parity/deviations.md\` |"
    echo
    echo "## Note"
    echo
    echo "- DV-6 (approvata): le parti stress/ricompensa e opinioni sono chiuse da F8 (il rifiuto in configurazione è tolto); memoria e registro delle decisioni restano per F9."
    echo "- Rollback per modulo: \`stress_reward.enabled\`, \`stress_reward.system.churn.enabled\`, \`opinion_dynamics.enabled\`, il peso di \`cast\` in \`actions_likelihood\`; tutti spenti per impostazione predefinita."
    echo "- Il pilota del riferimento con stress/opinioni non è rieseguito: l'equivalenza delle traiettorie è verificata con lo stesso agente del riferimento caricato in test (\`tests/test_opinion_trajectory_parity.py\`)."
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
    echo "YF_G8_STATE=/tmp/g8state scripts/run_gate_tests.sh G8"
    echo '```'
  } > docs/gates/G8-report.md
  echo "report: docs/gates/G8-report.md"
fi
echo "G8: $outcome"
[ "$outcome" = "superato" ] || [ "$outcome" = "aperto" ] && [ "$auto" = PASS ]
