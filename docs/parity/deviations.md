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

## Voci che sembrano deviazioni e non lo sono

* Corpo delle risposte 500: il riferimento invia una pagina HTML; YForum solleva `InvalidRequest(status=500)` (o un'eccezione) e
  l'adattatore risponde 500 senza corpo. Il confronto è sulla classe dello stato (Q-4).
* `/shutdown`: sotto il client di test il riferimento risponde sempre 500 (manca `werkzeug.server.shutdown`); YForum risponde 500
  allo stesso modo quando nulla ospita il server (nessun attore Ray, nessun hook): `ForumServerCore.shutdown` solleva `RuntimeError`.
  Il caso di successo (un attore Ray che esce) è in `tests/test_action_router.py` e nel test Ray.
* `/followers`: memorizzazione invertita e `username` sbagliato replicati (Q-23); l'ordinamento dell'ultimo arco è per `seq` (Q-22).
