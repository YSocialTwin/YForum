# Gate G10 (sourced by run_gate_tests.sh; uses its check(), rows, evidence, work, PY, commit, dirty, before, ray_pids).
# G10 is AUTOMATIC. Go only if: the ported tests (test_feed_reader_json, test_image_annotation_regressions) pass, the routes
# /news, /get_article, /get_article_by_title, /share, /image_post, /get_image_post and /comment_image answer as the reference
# (differential and golden replay), the feed reader reads the recorded feeds as the reference client does (same websites and
# articles, no network), and the dedupe of links in a round makes neither double posts nor lost ones. No-go if the dedupe
# produces double posts or loses some. "superato" only if every criterion was executed and met AND no F10 deviation awaits the
# person; otherwise "aperto" (or "non superato"). Rollback per service: the server modules news, image, image_post.
# The feeds of the tests are crafted from the shapes the reference reader meets (tests/fixtures/feeds/README.md), not recorded
# from live sites: replacing them with a recording is a person's decision. YF_G10_STATE=<folder> makes the steps resumable.
state="${YF_G10_STATE:-}"; [ -z "$state" ] || mkdir -p "$state"
runs="${YF_G10_RUNS:-${state:+$state/runs}}"; runs="${runs:-$work/runs}"; mkdir -p "$runs"
refroot="${YFORUM_REF_ROOT:-$(cd "$repo/.." && pwd)}"
day_timeout="${YF_G10_TIMEOUT:-150}"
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
if "$PY" -m black --version >/dev/null 2>&1 && "$PY" -m isort --version >/dev/null 2>&1 && "$PY" -m flake8 --version >/dev/null 2>&1; then
  rcheck lint "Lint come nella CI (flake8, black, isort)" bash -c "
    $PY -m flake8 YForum run_server.py run_client.py run_offline_gateway.py --count --select=E9,F63,F7,F82 &&
    $PY -m black --check -q YForum tests scripts tools run_server.py run_client.py run_offline_gateway.py &&
    $PY -m isort --check-only -q YForum tests scripts tools run_server.py run_client.py run_offline_gateway.py && echo 'lint passed'"
else
  echo "| Lint come nella CI (flake8, black, isort) | SALTATO | \`strumenti di lint non installati in questo ambiente\` |" >> "$rows"
fi
rcheck ported "Test portati dal riferimento (test_feed_reader_json, test_image_annotation_regressions)" $PY -m pytest -q -p no:cacheprovider -rs tests/test_feed_reader_json.py tests/test_image_annotation_regressions.py
rcheck recorded "Lettore dei feed su dati registrati (nessuna rete): numero e contenuto di siti e articoli, deduplica dei link, notizie solo-Reddit saltate, immagini; uguale al lettore del riferimento" $PY -m pytest -q -p no:cacheprovider -rs tests/test_news_feeds.py tests/test_news_feeds_differential.py
rcheck service "Servizi di notizie e immagini, azioni NEWS/IMAGE_POST/COMMENT_IMAGE/SHARE, deduplica nello stesso round (nessun post doppio, nessuno perso), generatori" $PY -m pytest -q -p no:cacheprovider -rs tests/test_news_service.py tests/test_news_actions.py tests/test_client_generators.py
rcheck differential "Differenziale contro il server del riferimento: /news, /get_article, /get_article_by_title, /share, /image_post, /get_image_post, /comment_image (risposte e righe scritte)" $PY -m pytest -q -p no:cacheprovider -rs tests/test_news_differential.py
rcheck golden "Replay delle tracce d'oro delle rotte di F3, F4, F5, F8, F9 e F10 (notizie e immagini comprese)" $PY -m pytest -q -p no:cacheprovider -rs tests/test_golden_replay.py
rcheck hashes "G6 ancora vero: hash dei prompt resi uguali a quelli del riferimento (tests/golden/prompt_hashes.json)" $PY -m pytest -q -p no:cacheprovider tests/test_prompt_equivalence.py tests/test_prompt_render_equivalence.py -rs
rcheck ci_a "Test della CI, parte A (marker unit e integration)" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs \$(ls tests/test_[a-c]*.py)"
rcheck ci_b "Test della CI, parte B" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs \$(ls tests/test_[d-q]*.py | grep -v test_recsys_differential)"
rcheck ci_b2 "Test della CI, parte B2 (differenziale dei recommender a 100 utenti e variante Redis)" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs tests/test_recsys_differential.py -k '100_users or redis'"
rcheck ci_c "Test della CI, parte C" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs \$(ls tests/test_[r-z]*.py | grep -v test_recsys_differential)"
rcheck provenance "Provenienza (hash dei file copiati, tabella) e indipendenza" $PY -m pytest -q -p no:cacheprovider tests/test_provenance.py tests/test_independence.py -rs
rcheck hashes "G6 ancora vero: hash dei prompt resi uguali a quelli del riferimento (tests/golden/prompt_hashes.json)" $PY -m pytest -q -p no:cacheprovider tests/test_prompt_equivalence.py tests/test_prompt_render_equivalence.py -rs
rcheck provenance "Provenienza (hash dei file copiati, tabella) e indipendenza" $PY -m pytest -q -p no:cacheprovider tests/test_provenance.py tests/test_independence.py -rs
rcheck parity "parity_status: nessuna rotta di una fase chiusa e rossa" bash -c "$PY scripts/parity_status.py > '$work/parity_table.txt'; rc=\$?; echo \"\$(grep -c ' verde ' '$work/parity_table.txt') routes verde, \$(grep -c 'non ancora' '$work/parity_table.txt') non ancora\"; exit \$rc"
rcheck ray "Test su Ray (marker ray, un cluster alla volta): G1-G10" $PY -m pytest -q -p no:cacheprovider -m ray

echo "[orphans] checking..."
for _ in $(seq 1 60); do
  after="$(ray_pids)"; orphans=""
  for pid in $after; do case " $before " in *" $pid "*) ;; *) orphans="$orphans $pid" ;; esac; done
  [ -z "$orphans" ] && break
  sleep 1
done
if [ -z "$orphans" ]; then echo "| Nessun processo Ray orfano | PASS | \`0 nuovi processi\` |" >> "$rows"
else echo "| Nessun processo Ray orfano | FAIL | \`$orphans\` |" >> "$rows"; nogo=1; fi

echo "[orphans] checking..."
for _ in $(seq 1 60); do
  after="$(ray_pids)"; orphans=""
  for pid in $after; do case " $before " in *" $pid "*) ;; *) orphans="$orphans $pid" ;; esac; done
  [ -z "$orphans" ] && break
  sleep 1
done
if [ -z "$orphans" ]; then echo "| Nessun processo Ray orfano | PASS | \`0 nuovi processi\` |" >> "$rows"
else echo "| Nessun processo Ray orfano | FAIL | \`$orphans\` |" >> "$rows"; nogo=1; fi

f10_open_ids="$(grep '^| DV-' docs/parity/deviations.md | grep 'awaiting person\|in attesa della persona' | grep '(F10)' | grep -oE '^\| DV-[0-9]+' | sed 's/| //' | tr '\n' ' ')"
g7_state="$(grep -m1 -oE 'Esito di G7: \*\*[a-z ]+\*\*' docs/gates/G7-report.md 2>/dev/null | sed 's/.*\*\*\(.*\)\*\*/\1/')"
g8_state="$(grep -m1 -oE 'Esito di G8: \*\*[a-z ]+\*\*' docs/gates/G8-report.md 2>/dev/null | sed 's/.*\*\*\(.*\)\*\*/\1/')"
g9_state="$(grep -m1 -oE 'Esito di G9: \*\*[a-z ]+\*\*' docs/gates/G9-report.md 2>/dev/null | sed 's/.*\*\*\(.*\)\*\*/\1/')"
auto=PASS; [ "$nogo" -eq 0 ] || auto=FAIL
if [ "$auto" != PASS ]; then outcome="non superato"
elif [ -n "$f10_open_ids" ]; then outcome="aperto"
else outcome="superato"; fi
crit() { grep "$1" "$rows" | grep -q '| PASS |' && echo soddisfatto || echo "NON soddisfatto"; }

if [ "$report" -eq 1 ]; then
  mkdir -p docs/gates
  {
    echo "# Rapporto del gate G10 (automatico)"
    echo
    echo "Esito di G10: **$outcome**. Controlli automatici: **$auto**. Fase F10: notizie (RSS) e immagini. Commit \`$commit\`$dirty, $(date -u +%Y-%m-%d) (UTC)."
    echo
    echo "Generato da \`scripts/run_gate_tests.sh G10\`; non si modifica a mano. Regola: G10 è \"superato\" solo se ogni criterio è stato eseguito e soddisfatto e nessuna deviazione di F10 attende la persona; se la deduplica produce post doppi o ne perde l'esito è \"non superato\"; con deviazioni in attesa l'esito resta \"aperto\"."
    echo
    echo "F10 è stata avviata su istruzione della persona (2026-11-05) con G7, G8 e G9 ancora aperti (G7: **${g7_state:-sconosciuto}**, G8: **${g8_state:-sconosciuto}**, G9: **${g9_state:-sconosciuto}**): G10 non cambia il loro stato."
    echo
    echo "## Controlli eseguiti"
    echo
    echo "| Controllo | Esito | Evidenza |"
    echo "|---|---|---|"
    cat "$rows"
    echo
    echo "## Criteri di G10, uno per uno"
    echo
    echo "| Criterio | Stato | Evidenza |"
    echo "|---|---|---|"
    echo "| Test portati passano (test_feed_reader_json, test_image_annotation_regressions) | $(crit 'Test portati') | \`tests/test_feed_reader_json.py\`, \`tests/test_image_annotation_regressions.py\` |"
    echo "| Prove con dati registrati: lettore dei feed uguale a quello del riferimento (siti e articoli), nessuna rete | $(crit 'Lettore dei feed') | \`tests/fixtures/feeds\`, \`tests/test_news_feeds_differential.py\` |"
    echo "| Le sette rotte di notizie e immagini: replay d'oro, differenziale, righe in route_tests.csv | $(crit 'Replay delle tracce') e $(crit 'Differenziale contro') | \`docs/parity/route_tests.csv\` |"
    echo "| La deduplica dei link nello stesso round non produce post doppi né ne perde | $(crit 'Servizi di notizie') | \`tests/test_news_actions.py\`, \`tests/test_news_differential.py\` |"
    echo "| G6 ancora vero: hash dei prompt uguali a quelli del riferimento | $(crit 'G6 ancora vero') | \`tests/test_prompt_equivalence.py\` |"
    echo "| Nessuna deviazione di F10 in attesa | $([ -z "$f10_open_ids" ] && echo "nessuna in attesa" || echo "**in attesa della persona**") | ${f10_open_ids:-nessuna}: \`docs/parity/deviations.md\` |"
    echo
    echo "## Che cosa è stato eseguito e che cosa no"
    echo
    echo "- Eseguito qui: tutto ciò che è nella tabella dei controlli con esito PASS."
    echo "- Le fixture dei feed sono costruite a mano sulle forme che il lettore del riferimento incontra (non registrate da siti reali; \`tests/fixtures/feeds/README.md\`): nessuna rete in CI. Una registrazione reale è una decisione della persona."
    echo "- Non è eseguito un pilota con notizie accese su più client: l'uguaglianza di numero e contenuto dei post è provata dal differenziale delle rotte e da quello del lettore dei feed a parità di scelte."
    echo
    echo "## Note"
    echo
    echo "- Le scritture di notizie e immagini sono azioni del batch (\`NEWS\`, \`IMAGE_POST\`, \`COMMENT_IMAGE\`, \`SHARE\`); l'id dell'articolo è calcolato dal client (DV-17). \`/share\` resta spento senza federazione."
    echo "- Rollback per servizio: moduli del server \`news\`, \`image\`, \`image_post\`; lato client la sezione \`news\`; \`news_reference_schema_500\` e \`news_reference_title_500\` riproducono i due 500 del riferimento."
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
    echo "git pull"
    echo "export YFORUM_REF_ROOT=<cartella con YServerReddit, YClientReddit e YSimulator>"
    echo "scripts/run_gate_tests.sh G10"
    echo '```'
  } > docs/gates/G10-report.md
  echo "report: docs/gates/G10-report.md"
fi
echo "G10: $outcome"
[ "$outcome" = "superato" ] || [ "$outcome" = "aperto" ] && [ "$auto" = PASS ]
