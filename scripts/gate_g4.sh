# Gate G4 (sourced by run_gate_tests.sh; uses its check(), rows, evidence, work, PY, commit, dirty, before, ray_pids).
# G4 is AUTOMATIC: the outcome is "superato" only when every criterion is met and no deviation of F4 is open. Anything
# else is "non superato" and the report says which criterion is the cause. Exit 0 = superato.
#
# The 10,000-user differential is long (about 15 minutes with the reference). It runs here unless YF_G4_DIFF_REPORT
# names a JSON-lines file written by an earlier run (``YF_DIFF_REPORT=<file> pytest -m differential``, with and without
# ``YF_DIFF_INDEXES=0``): then the file is read and the report says so.

# YF_G4_STATE=<folder>: each check stores its result there and a later run skips the checks already done (for runners that
# limit the time of one command); delete the folder to start again.
state="${YF_G4_STATE:-}"; [ -z "$state" ] || mkdir -p "$state"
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
rcheck ci_a "Test della CI, parte A (marker unit e integration: differenziale a 100 e 1.000 utenti e sul dataset reale ridotto)" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs \$(ls tests/test_[a-q]*.py)"
rcheck ci_b "Test della CI, parte B1 (differenziale a 100 utenti e variante Redis)" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs tests/test_recsys_differential.py -k '100_users or redis'"
rcheck ci_b1k "Test della CI, parte B1 (differenziale a 1.000 utenti e sul dataset reale ridotto)" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs tests/test_recsys_differential.py -k '1000_users'"
rcheck ci_b2 "Test della CI, parte B2" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs \$(ls tests/test_r*.py tests/test_s[a-x]*.py | grep -v test_recsys_differential)"
rcheck ci_c "Test della CI, parte C" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs \$(ls tests/test_s[y-z]*.py tests/test_[t-z]*.py)"
rcheck golden "Replay delle tracce d'oro delle rotte di F3 e F4 (/read, /search, /read_mentions, /follow_suggestions)" bash -c "
  $PY -m pytest -q -p no:cacheprovider tests/test_golden_replay.py tests/test_route_client.py &&
  $PY scripts/golden_replay_summary.py > '$work/golden_summary.txt' && tail -3 '$work/golden_summary.txt'"
rcheck recsys "Test dei recommender, della variante Redis e dei descrittori del client" $PY -m pytest -q -p no:cacheprovider tests/test_recsys_read.py tests/test_recsys_followers.py tests/test_recsys_ranked.py tests/test_recsys_interests.py tests/test_recsys_similar.py tests/test_recsys_search_mentions.py tests/test_recsys_follow.py tests/test_recsys_cache.py tests/test_client_recsys.py tests/test_synth_forum.py -rs
rcheck parity "parity_status: nessuna rotta di una fase chiusa e rossa" bash -c "$PY scripts/parity_status.py > '$work/parity_table.txt'; rc=\$?; echo \"\$(grep -c ' verde ' '$work/parity_table.txt') routes verde, \$(grep -c 'non ancora' '$work/parity_table.txt') non ancora\"; grep -m1 'Routes covered' '$work/parity_table.txt'; exit \$rc"
rcheck provenance "Provenienza (hash dei file copiati, tabella) e indipendenza" $PY -m pytest -q -p no:cacheprovider tests/test_provenance.py tests/test_independence.py -rs
rcheck tiebreak "docs/parity/recsys-tiebreak.md documenta la regola di ordinamento (anche a parità) di ogni modo e rotta" bash -c "
  for m in default rchrono rchrono_popularity rchrono_followers rchrono_followers_popularity top hot most_commented rchrono_comments common_interests common_user_interests similar_users_react similar_users_posts '/search' '/read_mentions' '/follow_suggestions'; do
    grep -q \"\\\`\$m\\\`\" docs/parity/recsys-tiebreak.md || { echo \"missing: \$m\"; exit 1; }; done; echo '16 voci presenti: passed'"

# the 10,000-user differential
diff_file="${YF_G4_DIFF_REPORT:-}"
if [ -n "$diff_file" ] && [ -s "$diff_file" ]; then
  diff_source="letto da $(basename "$diff_file") (non rieseguito)"
  echo "[differential] using $diff_file"
else
  diff_file="$work/diff10k.jsonl"; : > "$diff_file"
  diff_source="eseguito da questo script"
  rcheck diff10k "Differenziale a 10.000 utenti, tutti i modi e le rotte (configurazione predefinita)" bash -c "
    YF_DIFF_REPORT='$diff_file' $PY -m pytest -q -p no:cacheprovider -m differential tests/test_recsys_differential.py -rs"
  rcheck diff10k_idx "Differenziale a 10.000 utenti senza gli indici di Q-28 (diagnostica)" bash -c "
    YF_DIFF_INDEXES=0 YF_DIFF_REPORT='$diff_file' $PY -m pytest -q -p no:cacheprovider -m differential tests/test_recsys_differential.py -k 'mode_matches or follow_suggestions' -rs"
fi
check diffsummary "Differenziale a 10.000 utenti: nessuna differenza in nessun modo e rotta" bash -c "$PY scripts/g4_summary.py '$diff_file' > '$work/g4_table.txt'; rc=\$?; tail -2 '$work/g4_table.txt' | head -1; exit \$rc"
rcheck ray "Regressione G1/G2/G3 su Ray (marker ray)" $PY -m pytest -q -p no:cacheprovider -m ray

echo "[orphans] checking..."
for _ in $(seq 1 60); do
  after="$(ray_pids)"; orphans=""
  for pid in $after; do case " $before " in *" $pid "*) ;; *) orphans="$orphans $pid" ;; esac; done
  [ -z "$orphans" ] && break
  sleep 1
done
if [ -z "$orphans" ]; then echo "| Nessun processo Ray orfano | PASS | \`0 nuovi processi\` |" >> "$rows"
else echo "| Nessun processo Ray orfano | FAIL | \`$orphans\` |" >> "$rows"; nogo=1; fi

ci_line="A: $(last_line "$work/ci_a.log"); B1: $(last_line "$work/ci_b.log") / $(last_line "$work/ci_b1k.log"); B2: $(last_line "$work/ci_b2.log"); C: $(last_line "$work/ci_c.log")"; ray_line="$(last_line "$work/ray.log")"
parity="$($PY scripts/parity_status.py 2>&1)"
summary_json="$($PY scripts/g4_summary.py "$diff_file" --json 2>/dev/null || true)"
timing="$(echo "$summary_json" | $PY -c "
import json,sys
try: d=json.load(sys.stdin)
except Exception: print('? ? ? ? ?'); sys.exit()
t=d['timing']; a=t.get('default'); b=t.get('noindex')
f=lambda x: 'n/d' if x is None else ('ok' if not x['worse'] else 'peggiore in %d modi: %s' % (len(x['worse']), ', '.join(m.replace('read:','') for m in x['worse'])))
print('|'.join([f(a), f(b), str(d['differences']), str(len(d['missing']))]))")"
IFS='|' read -r t_default t_idx diff_total diff_missing <<< "$timing"
f4_open="$(grep '^| DV-' docs/parity/deviations.md | grep 'awaiting person' | grep -cE '^\| DV-([3-9]|[1-9][0-9])')"
f4_open_ids="$(grep '^| DV-' docs/parity/deviations.md | grep 'awaiting person' | grep -oE '^\| DV-([3-9]|[1-9][0-9])' | sed 's/| //' | tr '\n' ' ')"
golden="$($PY scripts/golden_replay_summary.py --json 2>/dev/null | $PY -c "
import json,sys
d=json.load(sys.stdin); g=d['groups'].values()
print(sum(x['replayed'] for x in g), sum(x['pass'] for x in g), sum(x['deviating'] for x in g), sum(x['unexplained'] for x in g))")"
set -- $golden; replayed="${1:-?}"; gpass="${2:-?}"; gdev="${3:-?}"; gunx="${4:-?}"
auto=PASS; [ "$nogo" -eq 0 ] || auto=FAIL
reasons=""
[ "$auto" = PASS ] || reasons="$reasons controlli falliti;"
[ "$t_default" = ok ] || reasons="$reasons tempo di /read a 10.000 utenti peggiore del riferimento nella configurazione predefinita ($t_default);"
[ "${f4_open:-0}" -eq 0 ] || reasons="$reasons deviazioni di F4 in attesa della persona (${f4_open_ids});"
if [ -z "$reasons" ]; then outcome="superato"; else outcome="non superato"; fi

if [ "$report" -eq 1 ]; then
  mkdir -p docs/gates
  {
    echo "# Rapporto del gate G4 (automatico)"
    echo
    echo "Esito di G4: **$outcome**."
    if [ -n "$reasons" ]; then echo; echo "Motivi:$reasons"; fi
    echo
    echo "Controlli automatici: **$auto**. Fase F4: recommender di contenuti e di follow. Commit \`$commit\`$dirty, $(date -u +%Y-%m-%d) (UTC)."
    echo
    echo "Generato da \`scripts/run_gate_tests.sh G4\`; non si modifica a mano. G4 è automatico: è \"superato\" solo se ogni criterio è soddisfatto e nessuna deviazione di F4 è aperta; una differenza che non si può eliminare è una deviazione che attende la persona (\`docs/parity/deviations.md\`), non un'eccezione."
    echo
    echo "## Controlli eseguiti"
    echo
    echo "| Controllo | Esito | Evidenza |"
    echo "|---|---|---|"
    cat "$rows"
    echo
    echo "## Criteri di G4, uno per uno"
    echo
    echo "| Criterio | Stato | Evidenza |"
    echo "|---|---|---|"
    echo "| 13 modi di /read, /search, /read_mentions, /follow_suggestions: liste ordinate uguali al riferimento (anche a parità) su dataset sintetici da 100, 1.000 e 10.000 utenti e su uno reale ridotto | $([ "$diff_total" = 0 ] && [ "$diff_missing" = 0 ] && [ "$auto" = PASS ] && echo soddisfatto || echo NON soddisfatto) | $diff_total differenze nei confronti a 10.000 utenti ($diff_source), confronti a 100/1.000 utenti e sul dataset reale nei test marcati integration (riga \"Test della CI\"); tabella sotto |"
    echo "| Parti casuali (default, random, /search, /read_mentions) | soddisfatto se i controlli sono PASS | confrontate per dimensione e appartenenza all'insieme dei candidati (SQL scritto a mano), mai per ordine; generatore iniettabile e con seed |"
    echo "| Replay delle tracce d'oro delle rotte di F4 | $([ "$gunx" = 0 ] && echo soddisfatto || echo NON soddisfatto) | $replayed passi riprodotti (F3 e F4), $gpass uguali al riferimento, $gdev con deviazione dichiarata, $gunx non spiegati |"
    echo "| Tempo di una richiesta /read a 10.000 utenti non peggiore del riferimento (D-7: margine di misura 10 %) | $([ "$t_default" = ok ] && echo soddisfatto || echo "NON soddisfatto nella configurazione predefinita") | predefinita: $t_default. Senza gli indici di Q-28 (diagnostica): $t_idx. Misure nella tabella sotto |"
    echo "| Regola di ordinamento a parità documentata per ogni modo | verificato dal codice | \`docs/parity/recsys-tiebreak.md\`, riga \"tiebreak\" sopra |"
    echo "| FollowRecommender (4 metodi + random) con leaning_bias e n_neighbors | verificato dal codice | righe \"follow_suggestions\" e \"Test dei recommender\" |"
    echo "| Variante Redis opzionale, spenta di default, coperta dagli stessi test (saltata se Redis manca) | parziale | provata con un client in memoria (\`tests/test_recsys_cache.py\`, differenziale a 100 utenti); il test con un Redis vero è saltato se \`YF_REDIS_URL\` non risponde, qui non c'era (Q-27) |"
    echo "| Classi del client ridotte a descrittori; set_recsys per agente e per esperimento | verificato dal codice | \`tests/test_client_recsys.py\` (confronto con le classi del riferimento) |"
    echo "| Provenienza: codice copiato con intestazione, riga in \`docs/provenance.md\` e test dell'hash | verificato dal codice | riga \"Provenienza\" sopra (\`hot_rank.py\`) |"
    echo "| Nessuna deviazione di F4 aperta | $([ "${f4_open:-0}" -eq 0 ] && echo soddisfatto || echo "**APERTO, tocca alla persona**") | in attesa: ${f4_open_ids:-nessuna}; decisioni Q-24..Q-28 in \`docs/decisions.md\` |"
    echo
    echo "## Differenziale a 10.000 utenti e tempi ($diff_source)"
    echo
    echo "Dataset sintetico di 10.000 utenti (thread profondi, voti, follow, post di pagine), campione fisso di 30 utenti più gli utenti limite (senza follower, senza post, senza interessi, pagina, primo e ultimo), 4 varianti di parametri per modo. Il riferimento (YServerReddit) risponde attraverso il client di test di Flask in un sottoprocesso, YForum in-process: i tempi sono la mediana per richiesta."
    echo
    cat "$work/g4_table.txt" 2>/dev/null | sed '/^differences:/,$d'
    echo
    echo "Confronto dei tempi (D-7): configurazione predefinita: $t_default; senza indici (diagnostica): $t_idx."
    echo
    echo "## Note"
    echo
    echo "- Test CI: \`$ci_line\`. Test Ray: \`$ray_line\`."
    echo "- Se la riga di lint è SALTATO, black, isort e flake8 non erano installati dove il gate è stato eseguito."
    echo "- I test marcati \`ray\` e \`differential\` restano fuori dalla CI."
    echo
    echo "## Avanzamento per fase e per rotta (\`scripts/parity_status.py\`)"
    echo
    echo '```'
    echo "$parity"
    echo '```'
    if [ -s "$evidence" ]; then echo; echo "## Dettaglio dei fallimenti"; echo; cat "$evidence"; fi
    echo
    echo "## Come rieseguirlo"
    echo
    echo '```bash'
    echo "pip install -r requirements-dev.txt"
    echo "export YFORUM_REF_ROOT=<cartella con i checkout di riferimento>"
    echo "scripts/run_gate_tests.sh G4                       # esegue anche il differenziale a 10.000 utenti"
    echo "YF_G4_DIFF_REPORT=<file.jsonl> scripts/run_gate_tests.sh G4   # legge un differenziale già eseguito"
    echo '```'
  } > docs/gates/G4-report.md
  echo "report: docs/gates/G4-report.md"
fi
echo "G4: $outcome"
[ "$outcome" = superato ]
