---
title: "Parameters"
subtitle: "Every setting of a run, with its meaning, its values and its default."
goal: "Find a setting, know what it does and which file holds it."
time: "reference"
tabs: false
---

A run is configured by two JSON files in the experiment folder, validated by JSON Schemas; this page is generated from those schemas, so it cannot drift.

<div class="ys-cols2">
<div><h3>1 · Server</h3><p><code>server_config.json</code>: seed, clients needed, timeout, database, Redis, annotations, stress, federation, human gateway and logs.</p></div>
<div><h3>2 · Client</h3><p><code>client_config.json</code>: time, models, population, activity, actions, agents, opinions, recommenders, news and communities.</p></div>
<div><h3>3 · Population</h3><p>An optional file of agents (<code>population.file</code>). See <a href="{{ site.baseurl }}/agents/">Agents and population</a>.</p></div>
</div>

Anything not written takes its default. The memory settings are many and advanced; leave them unset to use the defaults of the memory engine.

<div class="ys-params" data-src="{{ site.baseurl }}/assets/data/parameters.json"><noscript>Enable JavaScript to browse the parameters, or read <a href="https://github.com/YSocialTwin/YForum/blob/main/docs/configuration.md">docs/configuration.md</a>.</noscript></div>

## Where to next

- [Configuration]({{ site.baseurl }}/configuration/)
- [Database schema]({{ site.baseurl }}/database-schema/)
