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
| `top` | pool = the threads (`comment_to = -1`) `ORDER BY id DESC LIMIT min(4000, max(12 * limit, 400))`; score = likes - dislikes (only `like` and `dislike` rows); sorted in Python by `(score, id)` descending; `[:limit]` | equal score: newest first (higher id) | pool `ORDER BY seq DESC`; sort by `(score, seq)` descending; Python slice (a negative limit drops the last ones) |
| `hot` | same pool; score `sign(net) * log10(\|net\| + 1) + round / round_decay` plus a jitter `u * j` (`u` = sha256 of `viewer\|current round\|post` as a fraction of 2^64, `j` = `j1` up to `hot_vote_thresh1` votes, `j2` up to `hot_vote_thresh2`, else none); sorted by `(score, id)` descending | equal score: newest first | the same formulas (copied, `docs/provenance.md`); the three integers hashed are `seq` of the user, of the current round and of the post (in a converted database the old ids); the round of a post is `rounds.seq`; an unknown viewer id hashes its legacy number, else -1; tuning values read with the reference's fall-backs |
| `most_commented` | same pool; score = number of comments of the thread (`thread_id = thread of the post`, `comment_to != -1`, **all rounds**, not only visible ones); sorted by `(count, id)` descending | equal count: newest first | same |
| `rchrono_comments` | same pool sorted by `(comments, id)` descending; the first list is the threads of followed accounts `[:int(limit * ratio)]`, the second (when the quota is not 0) the rest `[:limit - int(limit * ratio)]`; Python slices | equal comments: newest first | same |
| `common_interests` | for the followed accounts, then (quota `> 0`) the others: join `post` with `post_topics`, keep the topics the user has (`user_interest`, distinct), `GROUP BY post.id ORDER BY count(topic) DESC LIMIT n`; the user's own posts are left out; for articles every post with an article | equal match count: **newest first** (observed on SQLite: the sort of the grouped rows puts equal keys in reverse id order; checked on 100 users x 4 variants, 1,000 and 10,000 users) | `GROUP BY post.id, post.seq ORDER BY matches DESC, seq DESC` |
| `common_user_interests` | users (not the viewer) that have an interest of the viewer, split into followed (`get_follows`) and the others; for each list the posts they liked or disliked in the window: `GROUP BY post.id ORDER BY count(reactions) DESC, id DESC LIMIT n`; a list with no post falls back to `GROUP BY post.id LIMIT n` (the oldest visible posts, no exclusion of the viewer's posts); both lists are always built and concatenated | equal reaction count: newest first; the fallback: **oldest first** (observed: the grouped scan is by ascending id); a user without interests gets the fallback twice (`[1, 2, 1, 2]`) | the same queries; the list of users is a subquery; `seq` for ids; the fallback orders by `seq` ascending |
| `similar_users_react` | "similar users" = `SELECT user.id, sum(<profile matches>) + (1 - abs(age - age_target) / 100) FROM user_mgmt WHERE id != uid ORDER BY score DESC LIMIT limit`: the query is an aggregate without `GROUP BY`, so it returns **one row** whose `user.id` is the one SQLite takes from the first row scanned: the first user (lowest id) other than the viewer, not the most similar one (observed on 100, 1,000 and 10,000 users; Q-24). Then the posts those users liked (`like` only): `GROUP BY post.id ORDER BY count DESC, id DESC LIMIT limit`, falling back to the oldest visible posts when there are none. An unknown viewer: 500 | equal like count: newest first; fallback oldest first | the first user by `seq` other than the viewer (`LIMIT 0` gives no user); same post query and fallback; unknown viewer or none: 500 |
| `similar_users_posts` | the same "similar user"; then its posts in the window `ORDER BY id DESC LIMIT limit` | ids are unique | `ORDER BY seq DESC` |
