# Deviazioni di YForum dalle tracce d'oro (F3)

Elenco delle differenze fra YForum e il riferimento che il replay delle tracce (`tests/test_golden_replay.py`) non può
far sparire e che la persona rivede a G3. Un passo che differisce e non è qui elencato fa fallire il test; un passo elencato
che non differisce più lo fa fallire a sua volta. Il corso normale delle cose (id UUID al posto degli interi, pagina HTML 500
al posto di un errore) **non** è una deviazione: è la mappatura dichiarata in `golden_replay.md` e il confronto è esatto
modulo quella mappatura.

Colonna *Passo*: `gruppo:nome del passo` (come in `requests.json`), oppure `db:gruppo.tabella` per una differenza che si vede
solo nel database finale, oppure `n/a` se le tracce non la mostrano.

| ID | Rotta | Passo | Comportamento del riferimento | Comportamento di YForum | Motivo | Stato |
| --- | --- | --- | --- | --- | --- | --- |
| DV-1 | `/reaction` | `db:s30_misc.reactions` | con `post_id` non numerico (`"abc"`) risponde 500 ma ha già scritto una riga in `reactions` con `post_id = 'abc'` | risponde 500 e non scrive nulla: l'id è validato prima dell'inserimento | un id che non è un identificatore non può stare in una colonna di UUID con chiave esterna (PostgreSQL la rifiuterebbe); la riga del riferimento è un residuo, non una dinamica | awaiting person |
| DV-2 | `/reaction` | `n/a` | ogni reazione legge tutte le righe di `post_sentiment` del post (anche quelle scritte dalle reazioni precedenti) e ne scrive una per ognuna: crescita esponenziale (Q-5) | le righe di sentiment di reazione derivano solo dal testo del post (`is_reaction = 0`): crescita lineare | decisione Q-5 (G0): il riferimento corretto in questo punto è la base dell'equivalenza. Le tracce non lo mostrano perché l'annotazione del sentiment è spenta nella configurazione di registrazione; è coperto da `tests/test_reaction.py::test_sentiment_rows_grow_linearly_not_exponentially` | awaiting person |
| DV-3 | `/read` | `db:s20_content.recommendations` | con un `uid` che non esiste e una lista non vuota scrive comunque una riga in `recommendations` (SQLite non applica la chiave esterna) | non scrive la riga: la chiave esterna verso `user_mgmt` la rifiuterebbe; la risposta della rotta non cambia; gli id delle righe successive non hanno il vuoto che il riferimento lascia (il replay rinumera) | un id che non è un utente non può stare in una colonna con chiave esterna (come DV-1); la riga del riferimento è un residuo, non una dinamica; è coperto da `tests/test_recsys_read.py` | approvata dalla persona (2026-11-04) |
| DV-4 | `/search` | `n/a` | con più di 10 hashtag usati dall'utente tiene i 10 con id più basso (ordine di creazione); due hashtag creati dallo stesso post hanno ordine di id noto solo al riferimento | tiene i 10 con il primo uso più antico (il `seq` più basso di un post che li porta, Q-25); se il taglio cade fra hashtag creati dallo stesso post la scelta può differire (il campione resta casuale e dentro le righe dei suoi hashtag) | `hashtags` non ha `seq` e aggiungerlo cambia lo schema di G2 (allowlist A-2, adattamento di YWeb): da decidere con Q-25 (opzione B lo elimina). Il differenziale conta i casi in `search/DV-4` | approvata dalla persona (2026-11-04) |
| DV-5 | `/read`, `/follow_suggestions` | `n/a` | a 10.000 utenti la mediana di una richiesta `/read` è tra 14 e 27 ms nei modi che ordinano per reazioni, thread o commenti (nessun indice: legge le tabelle per intero) | senza indici (configurazione predefinita) 10 modi su 13 sono più lenti del riferimento oltre il margine del 10 % di D-7 (fino a 2 volte, `common_user_interests` 146 contro 81 ms, `/follow_suggestions` 74 contro 42 ms); con gli indici opzionali di Q-28 tutti i modi sono sotto il riferimento (mediana 4,3 contro 18,0 ms) | il database di YForum è 8 volte più grande per gli id UUID (D-1); gli indici cambierebbero lo schema approvato a G2: da decidere con Q-28. Le liste sono identiche in ogni caso (0 differenze) | chiusa (2026-11-04): Q-28 = B, indici accesi di default (A-19); misure a 10.000 utenti nella configurazione predefinita entro il margine di D-7 in tutti i 13 modi |

## Voci che sembrano deviazioni e non lo sono

* Corpo delle risposte 500: il riferimento invia una pagina HTML; YForum solleva `InvalidRequest(status=500)` (o un'eccezione) e
  l'adattatore risponde 500 senza corpo. Il confronto è sulla classe dello stato (Q-4).
* `/shutdown`: sotto il client di test il riferimento risponde sempre 500 (manca `werkzeug.server.shutdown`); YForum risponde 500
  allo stesso modo quando nulla ospita il server (nessun attore Ray, nessun hook): `ForumServerCore.shutdown` solleva `RuntimeError`.
  Il caso di successo (un attore Ray che esce) è in `tests/test_action_router.py` e nel test Ray.
* `/followers`: memorizzazione invertita e `username` sbagliato replicati (Q-23); l'ordinamento dell'ultimo arco è per `seq` (Q-22).

## Fase F5

Nessuna deviazione di F5. Ciò che si è osservato e perché non lo è: l'agente rule-based non segue mai e YForum lo riproduce (Q-30); la riga `Admin` del database pulito del
riferimento è una domanda aperta (Q-31) che non altera la simulazione; dopo un riavvio gli id generati dal server cambiano ma il contenuto è lo stesso (Q-30).

## Fase F6

| ID | Rotta/ambito | Tabella | Riferimento | YForum | Perché | Stato |
|---|---|---|---|---|---|---|
| DV-6 | agente LLM (F6; stress/ricompensa e opinioni chiuse da F8) | `n/a` | memoria dell'agente, affetto proattivo e registro delle decisioni accesi per impostazione predefinita (la memoria fa richiami a discussioni precedenti e riscrive le risposte); stress/ricompensa e dinamica delle opinioni (F8: ora implementati come nel riferimento, spenti per impostazione predefinita e abilitabili per esperimento; la parte è chiusa) | memoria, affetto proattivo e registro delle decisioni spenti (F9): la configurazione rifiuta di accenderli, i ganci sono vuoti; il resto del comportamento è il codice del riferimento | fuori dallo scopo del piano di F6 (Q-35); nella baseline `/memory/get_context` risponde 500, quindi il richiamo non si manifesta nelle tracce | approvata dalla persona (2026-11-05) |
| DV-7 | agente LLM (F6) | `n/a` | tra più candidati con lo stesso punteggio la scelta usa l'id numerico | l'ordine di riga | gli id sono UUID (D-1); la parte sul sentiment vuoto è chiusa da F7 (`/get_sentiment` ora risponde come il riferimento) | approvata dalla persona (2026-11-05) |
| DV-8 | servizio di annotazione (F7) | `n/a` | la tossicità è calcolata nel processo del server, in modo sincrono dentro la richiesta (Detoxify o API Perspective) | un pool di thread con coda limitata (modello caricato una volta per processo); le righe sono scritte nell'ordine di sottomissione e il pool è svuotato prima che il client sia contato al barrier del round, quindi il contenuto del database è lo stesso; con `annotation_workers=0` il comportamento è sincrono come nel riferimento | la specifica parla di attori Ray: i thread danno lo stesso effetto (modello caricato una volta, scritture fuori dal percorso della richiesta, barrier che attende) senza un attore per modello; Q-38 | approvata dalla persona (2026-11-05, "approvati") |
| DV-9 | agente LLM (F8): opinioni e stress/ricompensa | `n/a` | ogni scrittura (`/set_user_opinions`, `/set_stress_reward_variations`) è una richiesta immediata | le scritture del client sono azioni raccolte e inviate a ogni passo dell'agente (`apply_actions`): uno stato letto nello stesso passo non vede le scritture dello stesso passo; il risultato è lo stesso fra un passo e l'altro | l'unico scrittore del server è `apply_actions` (architettura a lotti, Q-16); Q-40 | in attesa della persona |
| DV-10 | `/set_user_custom_features`, `/set_stress_reward_variations` | `s10_time_users:set_user_custom_features unknown user id (FK not enforced)`; `s10_time_users:get_user_custom_features for that unknown id` | con un `user_id` che non esiste scrive righe orfane (SQLite non applica la chiave esterna) e risponde 200 | risponde 400 (500 per le variazioni di stress) e non scrive | le chiavi esterne sono vincoli dello schema di YForum e valgono anche su PostgreSQL; solo per ingressi non validi | in attesa della persona |
| DV-11 | `/set_user_interests`, `/cast_preference` (F5) | `s10_time_users:set_user_interests unmapped interest id 99999 (row stored, joins away)`; `s30_misc:vote nonexistent content`; `s30_misc:vote unknown user`; `s30_misc:vote null preference` | con un id di interesse, un utente o un contenuto che non esistono, o un voto nullo, scrive la riga (SQLite non applica la chiave esterna) e risponde 200 | risponde 500 e non scrive | i riferimenti sono vincoli dello schema di YForum (anche su PostgreSQL); solo per ingressi non validi | in attesa della persona |

