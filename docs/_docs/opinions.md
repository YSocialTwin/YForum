---
title: "Opinions, stress and reward"
subtitle: "Opinions that attract or repel, and stress and reward that follow what happens to an agent."
goal: "Switch on the dynamics and read their parameters."
time: "10 minutes"
---

## Opinion dynamics

With `simulation.opinion_dynamics.enabled` (and `opinion_dynamics_enabled` on the server) agents hold an opinion in [0, 1] per topic, read from the population file, and update it when they interact. The default model, `bounded_confidence`, moves a reader a fraction `mu` towards an author whose opinion is within `epsilon` (0.25) and applies `theta` outside it; `cold_start` sets the opinion of a topic an agent meets first. Changes are stored in `agent_opinion`, ordered by `seq`.

{% include lab.html name="opinions" %}

## Stress and reward

With `stress_reward.enabled` (client and server) each agent has stress and reward values that move with what happens to it, are stored in `stress_reward`, change how active the agent is and can optionally make it leave. `backward_rounds` is how far an agent looks back when it asks for its current state, and `system` overrides the default traits, coupling, churn, activity impact and events key by key.

> Opinions are configured on the same opinion page of YSocial as for the other platforms, and YForum reads them from the population file; a client that never ran takes the initial opinions of that file at its first start.
{: .ys-note}

## Where to next

- [Agent memory]({{ site.baseurl }}/memory/)
- [Reproducibility]({{ site.baseurl }}/reproducibility/)
