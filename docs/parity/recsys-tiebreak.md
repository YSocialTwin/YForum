# Ordering and tie-break rules of the recommenders (F4)

For every mode of `/read` (and the other F4 routes) this file records how the reference (YServerReddit, `routes/content_management.py`,
`utils.py`, `routes/interaction_management.py`) orders its answer **including ties**. The rules are part of the dynamics of the
simulation (which post is shown first decides what agents react to), so YForum replicates them and does not improve them
(Q-4). Where the reference orders by the autoincrement `id`, YForum orders by `seq` with the same direction (Q-2): in a database
converted with `YForum/utils/legacy_convert.py` the `seq` of a row is its old id, in a new one it is the creation order.

Every rule below was checked against the real reference by `tests/test_recsys_differential.py` (the 100- and 1,000-user datasets in
the default suite, the 10,000-user dataset with `-m differential`): the ordered lists are equal for every sampled user, mode and
parameter variant. Where a rule comes from observation of SQLite (the SQL leaves the order open) the row says "observed".

## Common to all modes

| Aspect | Reference | YForum |
| --- | --- | --- |
| Visible rounds | `Post.round >= current_round.id - visibility_rounds`; `current_round` is the row with the highest id | `rounds.seq >= max(rounds.seq) - visibility_rounds` through a join on `post.round`; no round at all: 500 |
| Own posts | `Post.user_id != uid` in the candidate queries; **not** applied in the articles branch of `rchrono`, `rchrono_popularity`, `top`, `hot`, `most_commented`, `rchrono_comments` and `default` (the pages are the candidates) | same, per mode |
| `limit` | `int(limit)`; unreadable or missing: 10. SQL `LIMIT n`: `n = 0` empty, `n < 0` unbounded (SQLite). Python slices `[:n]` (modes that rank in Python): a negative `n` drops the last elements | same (`sql_limit` for SQL, plain slices for Python) |
| Follower quota | `followers_ratio` unreadable: 1; below 1: `int(limit * ratio)` from followed accounts, the rest from everybody; 1 or more: all `limit` from followed accounts, no second list | same |
| Followed accounts | `get_follows`: rows `follow.user_id = uid`, `follower_id != uid`, grouped by `follower_id`, kept when the number of rows of the pair is odd | same query (a subquery, so no long `IN` list) |
| Unknown or missing user | `uid` unreadable: `None` (no exclusion, no followed accounts); unknown id: nothing excluded | same; an id that is not a UUID is "no user" |
| Result row | ids in the order of the list(s), lists concatenated (followed first); the same id may appear twice | same |
| `recommendations` | one row (`user_id`, ids joined by `\|`, current round id) when the list is not empty; `uid` null with a non-empty list: 500 | same; no row for a user that does not exist (DV-3); ids are UUIDs |
| Unknown mode | the `default` branch (random order) | same |
| Random order | `ORDER BY random()`: SQLite's generator, not seedable | `random.Random` injected in the services (`ServiceConfig.seed`); tests compare by membership and size |

## Modes

| Mode | Reference ordering | Ties | YForum |
| --- | --- | --- | --- |
| `default` | `ORDER BY random() LIMIT n` over the candidates | none (random) | `rng.sample` of the candidate ids; `n` clipped to the number of candidates; `n < 0` returns all, shuffled |
| `rchrono` | `ORDER BY id DESC LIMIT n` | ids are unique | `ORDER BY seq DESC` |
| `rchrono_popularity` | `ORDER BY reaction_count DESC, id DESC LIMIT n`; the answer is `[posts, []]` | decided by the second key: newest first | `ORDER BY reaction_count DESC, seq DESC` |
| `rchrono_followers` | followed accounts: `ORDER BY id DESC LIMIT int(limit * ratio)`; then, when the second quota is not 0, everybody else (the posts already taken are left out with `id NOT IN (...)`) `ORDER BY id DESC LIMIT limit - int(limit * ratio)`; the second list may hold posts of followed accounts that did not fit the quota | ids are unique | the same two queries with `seq`; a long exclusion list is applied after the query (parameter cap), same answer |
| `rchrono_followers_popularity` | as above with `ORDER BY reaction_count DESC, id DESC` in both lists | newest first within equal counts | as above with `reaction_count DESC, seq DESC` |
