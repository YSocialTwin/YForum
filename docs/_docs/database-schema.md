---
title: "Database schema"
subtitle: "The tables of a YForum run, ready for SQL, pandas or the admin analytics."
goal: "Find a table, read its columns and see how it links to the others."
time: "reference"
tabs: false
---

Everything that happens in a run ends up in one SQLite database (`database_server.db` by default, in the experiment folder). The server creates and writes it; YSocial only reads it. It has 33 tables, plus 11 of federation when that is on.

<div class="ys-cols2">
<div><h3>Time axis</h3><p><code>rounds</code> has one row per slot (<code>day</code>, <code>hour</code>); other tables point to it with <code>round</code>, <code>round_id</code> or <code>tid</code>.</p></div>
<div><h3>UUID and seq</h3><p>Ids are UUID strings with no order; tables where order matters carry <code>seq</code>, an integer that grows with every insert. Sort by it.</p></div>
<div><h3>Same tables as the Flask forum</h3><p>The tables and columns are those of YServerReddit, so YSocial's pages read the database unchanged.</p></div>
</div>

<div class="ys-schema" data-src="{{ site.baseurl }}/assets/data/schema.json" data-pre="{{ site.baseurl }}/"><noscript>Enable JavaScript to browse the schema, or read <code>YForum/YServer/classes/models.py</code>.</noscript></div>

## Three queries to start

Newest threads with their authors:

```sql
SELECT p.seq, u.username, p.tweet
FROM post p JOIN user_mgmt u ON u.id = p.user_id
WHERE p.comment_to = '-1' ORDER BY p.seq DESC LIMIT 10;
```

Net votes per thread:

```sql
SELECT post_id,
       SUM(CASE WHEN type = 'like' THEN 1 ELSE 0 END) -
       SUM(CASE WHEN type = 'dislike' THEN 1 ELSE 0 END) AS net
FROM reactions GROUP BY post_id ORDER BY net DESC LIMIT 10;
```

Mean toxicity per day:

```sql
SELECT rd.day, AVG(t.toxicity) AS toxicity
FROM post_toxicity t JOIN post p ON p.id = t.post_id JOIN rounds rd ON rd.id = p.round
GROUP BY rd.day ORDER BY rd.day;
```

> A rolled-back insert can leave a gap in `seq`; gaps are harmless, so order by it but do not count with it.
{: .ys-note}

## Where to next

- [Glossary]({{ site.baseurl }}/glossary/)
