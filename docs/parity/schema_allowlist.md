# Schema allowlist (F2)

Every difference between the YForum schema and the reference schema, grouped into numbered entries. `scripts/schema_diff.py`
applies exactly these entries (one rule per id) and exits 1 on any difference no entry covers; `tests/test_schema_diff.py`
checks that this file and the rules list the same ids and that each rule is used. Status of every entry: **approved by the person, 2026-11-04 (gate G2)**.

Reference schemas compared (`docs/parity/ref_schema/`): `clean` (the shipped clean file), `migrated` (after the reference
start-up migrations and `create_all`), `migrated_federation` (plus the federation tables).

| Id | Entry | Reason | Applies to |
| --- | --- | --- | --- |
| A-1 | Id columns: integer -> UUID string `VARCHAR(36)`. Primary keys, every foreign-key-like column (`*_id`, `user_id`, `post_id`, `tid`, `uid`, `iid`, `vid`, ...), round references (`round`, `joined_on`, `left_on`, `last_fetched`, `fetched_on`, `from_round`, `submitted_round_id`, `round_id`), the `comment_to` / `shared_from` / `thread_id` / `id_post` references. Where the reference stores `-1` for "none" YForum stores the string `'-1'` (`NO_VALUE`). | D-1: UUID identifiers. The complete list of columns is the output of `scripts/schema_diff.py --json` (kind `column_type`), 113 columns in `migrated_federation`. | all |
| A-2 | New column `seq` (INTEGER, NOT NULL, UNIQUE) on the 14 tables of `models.SEQ_TABLES` (`articles`, `follow`, `images`, `interests`, `mentions`, `post`, `post_sentiment`, `reactions`, `rounds`, `user_mgmt`, `agent_opinion`, `memory_*`). | Q-2: the reference orders by the autoincrement id; with UUIDs the order is kept by a server-assigned monotonic number, never by the UUID. | all |
| A-3 | `UNIQUE(day, hour)` on `rounds`. | Q-8: one round per (day, hour); the reference only relies on it implicitly. A source database with duplicates is rejected by the converter. | all |
| A-4 | Table `schema_migrations` (registry of applied migration versions). | Makes the additive migrations idempotent and auditable (Q-13). | all |
| A-5 | Tables created by the reference `create_all` at start-up (12 tables: `agent_custom_features`, `agent_opinion`, `memory_*`, `reported`, `simulation_client`, `stress_reward`, `sys_messages`) are absent from the shipped clean file. | Reference-internal: the clean file is older than the models. YForum creates all tables at once. | `clean`, real databases |
| A-6 | `websites.fetch_images_from_url` (BOOLEAN) and `websites.fetch_images_timeout` (INTEGER). | Declared by the reference `modals.py` (Q-3) but missing from the shipped file and from the reference migrations. | all |
| A-7 | A length limit on a string column that the shipped file declares as plain `TEXT` (36 columns, e.g. `post.tweet` 500, `user_mgmt.username`-like columns, `websites.rss` 200). | The reference models declare `String(n)`; the file is hand-made. YForum follows the models. SQLite does not enforce it; PostgreSQL does. | all |
| A-8 | NOT NULL where the shipped file allows NULL (`post.round`, `follow.round`, `reactions.*`, `voting.*`, `websites.*`, ...). | The reference models declare `nullable=False`; the file is hand-made. YForum follows the models. | all |
| A-9 | Nullable where the shipped file says NOT NULL: `post_sentiment.is_post/is_comment/is_reaction`, `post_toxicity.toxicity`, `user_mgmt.is_page`, `user_mgmt.round_actions`. | The reference models declare them nullable (defaults applied by the ORM); YForum follows the models. | all |
| A-10 | No foreign key from the round-valued columns (`follow.round`, `post.round`, `reactions.round`, `recommendations.round`) to `rounds.id`. | The file declares them, the models do not. The columns hold the round id as a string; a constraint would make bulk imports and the `'-1'` style sentinels order-dependent. Integrity is kept by the application and checked by the migration tests. | all |
| A-11 | `post_topics.topic_id` references `interests.iid` in YForum; the shipped file references `interests.interest` (a text column). | The file's target is a name, not a key (an anomaly in the reference); the logical meaning is the interest id. | all |
| A-12 | Foreign keys declared by the models and absent from the file: `post.image_post_id -> image_posts.id`, `voting.content_id -> post.id`. | YForum follows the models. | all |
| A-13 | No `UNIQUE(article_id, topic_id)` on `article_topics`. | Present only in the shipped file; the models do not declare it. | all |
| A-14 | The memory indexes end with `seq` instead of `id` (`memory_interaction_events`, `memory_items`). | They exist to read rows in insertion order; `seq` is the order column (Q-2). | `migrated`, `migrated_federation`, `clean` |
| A-15 | The comment dedupe index and the client-action-id index on `post` use the string sentinel (`comment_to <> '-1'` instead of `<> -1`); on the `clean` target they are extra because they are added by the reference migrations. | The sentinel is a string (A-1). | all |
| A-16 | Columns added by the reference migrations to the clean file: `post.is_moderation_comment`, `post.moderated`, `user_mgmt.cover_image`. | The additive migrations are ported (F2); the clean file is pre-migration. | `clean`, real databases |
| A-17 | `UNIQUE(username)` and `UNIQUE(email)` on `user_mgmt`. | Declared by the models; absent from the shipped file. | all |
| A-18 | No foreign key from `agent_opinion.id_post` to `post.id`. | The column holds the sentinel `'-1'` ("no post", the reference default); with the constraint PostgreSQL refuses every such row (found by the YWeb compatibility run on PostgreSQL; the reference has the same latent defect, SQLite does not enforce it). | all |
| A-19 | Ten non-unique indexes for the recommender queries (`ix_recsys_*` on `post`, `reactions`, `follow`, `post_topics`, `user_interest`; list in `sql_recsys.PERFORMANCE_INDEXES`). | Q-28: at 10,000 users the reference queries read whole tables; with the indexes the 13 `/read` modes are within the D-7 margin of the reference. The reference has no such indexes. They are created at server start and after `/change_db` with `CREATE INDEX IF NOT EXISTS` (idempotent); `ServiceConfig(extra={"recsys_indexes": False})`, the `recsys_indexes` key of the simulation configuration or `YFORUM_RECSYS_INDEXES=0` turns that off for diagnostics. Approved by the person, 2026-11-04 (Q-28 = B, gate G4). | all |

Not in this list because no difference exists: the columns YWeb reads that are absent from the reference are discussed in
`docs/parity/yweb_queries.md` and `docs/decisions.md`; no column was added for them.
