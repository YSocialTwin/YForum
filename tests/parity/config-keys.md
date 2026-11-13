# Chiavi di configurazione del riferimento

Generato da `tools/gen_inventories.py` con i default dei file di esempio.

## YServerReddit `config_files/exp_config.json`

| Chiave | Default |
|---|---|
| `debug` | `"True"` |
| `host` | `"0.0.0.0"` |
| `modules` | `["news", "voting", "image", "image_post"]` |
| `name` | `"small"` |
| `perspective_api` | `null` |
| `port` | `5010` |
| `reset_db` | `"True"` |

## YClientReddit `config_files/config.json`

| Chiave | Default |
|---|---|
| `agents.age.max` | `60` |
| `agents.age.min` | `18` |
| `agents.anti_repetition_enabled` | `true` |
| `agents.anti_repetition_window_comments` | `6` |
| `agents.attention_window` | `336` |
| `agents.big_five.ag` | `["friendly/compassionate", "critical/judgmental"]` |
| `agents.big_five.co` | `["efficient/organized", "extravagant/careless"]` |
| `agents.big_five.ex` | `["outgoing/energetic", "solitary/reserved"]` |
| `agents.big_five.ne` | `["sensitive/nervous", "resilient/confident"]` |
| `agents.big_five.oe` | `["inventive/curious", "consistent/cautious"]` |
| `agents.comment_max_chars` | `220` |
| `agents.comment_max_sentences` | `2` |
| `agents.daily_actions.max` | `3` |
| `agents.daily_actions.min` | `1` |
| `agents.education_levels` | `["high school", "bachelor", "master", "phd"]` |
| `agents.forum_post_structure_strict` | `true` |
| `agents.interests` | `["improbable sports", "bad tv shows", "niche music", "surreal science fiction", ` |
| `agents.languages` | `["english"]` |
| `agents.llm_agents` | `["llama3.2"]` |
| `agents.llm_v_agent` | `["minicpm-v"]` |
| `agents.max_length_thread_reading` | `4` |
| `agents.memory_cross_thread_callback_min_score` | `0.8` |
| `agents.memory_high_affect_callback_retry_count` | `1` |
| `agents.memory_high_affect_enabled` | `false` |
| `agents.memory_high_affect_llm_fallback` | `true` |
| `agents.memory_high_affect_max_chars` | `900` |
| `agents.memory_high_affect_max_items` | `6` |
| `agents.memory_high_affect_rule_threshold` | `0.55` |
| `agents.memory_high_affect_search_k` | `12` |
| `agents.memory_high_affect_uncertain_high` | `0.7` |
| `agents.memory_high_affect_uncertain_low` | `0.35` |
| `agents.memory_nuance_planner_enabled` | `false` |
| `agents.memory_prompt_mode` | `"subtle_forum"` |
| `agents.memory_reply_context_max_chars` | `280` |
| `agents.memory_vote_signal_only` | `true` |
| `agents.n_interests.max` | `10` |
| `agents.n_interests.min` | `4` |
| `agents.nationalities` | `["American"]` |
| `agents.political_leanings` | `["Democrat", "Republican", "Independent"]` |
| `agents.post_max_chars` | `420` |
| `agents.post_max_sentences` | `3` |
| `agents.probability_of_daily_follow` | `0.1` |
| `agents.reading_from_follower_ratio` | `0.6` |
| `agents.reply_length_enforcement_enabled` | `true` |
| `agents.reply_rewrite_max_attempts` | `1` |
| `agents.reply_trim_fallback_enabled` | `true` |
| `agents.round_actions.max` | `3` |
| `agents.round_actions.min` | `1` |
| `agents.style_elaborate_enabled` | `false` |
| `agents.toxicity_levels` | `["absolutely no", "no", "moderately", "extremely"]` |
| `posts.emotions.admiration` | `null` |
| `posts.emotions.amusement` | `null` |
| `posts.emotions.anger` | `null` |
| `posts.emotions.annoyance` | `null` |
| `posts.emotions.approval` | `null` |
| `posts.emotions.caring` | `null` |
| `posts.emotions.confusion` | `null` |
| `posts.emotions.curiosity` | `null` |
| `posts.emotions.desire` | `null` |
| `posts.emotions.disappointment` | `null` |
| `posts.emotions.disapproval` | `null` |
| `posts.emotions.disgust` | `null` |
| `posts.emotions.embarrassment` | `null` |
| `posts.emotions.excitement` | `null` |
| `posts.emotions.fear` | `null` |
| `posts.emotions.gratitude` | `null` |
| `posts.emotions.grief` | `null` |
| `posts.emotions.joy` | `null` |
| `posts.emotions.love` | `null` |
| `posts.emotions.nervousness` | `null` |
| `posts.emotions.optimism` | `null` |
| `posts.emotions.pride` | `null` |
| `posts.emotions.realization` | `null` |
| `posts.emotions.relief` | `null` |
| `posts.emotions.remorse` | `null` |
| `posts.emotions.sadness` | `null` |
| `posts.emotions.surprise` | `null` |
| `posts.emotions.trust` | `null` |
| `posts.visibility_rounds` | `36` |
| `servers.api` | `"http://127.0.0.1:5010/"` |
| `servers.llm` | `"http://127.0.0.1:11434/v1"` |
| `servers.llm_api_key` | `"NULL"` |
| `servers.llm_max_tokens` | `800` |
| `servers.llm_temperature` | `0.6` |
| `servers.llm_v` | `"http://127.0.0.1:11434/v1"` |
| `servers.llm_v_api_key` | `"NULL"` |
| `servers.llm_v_max_tokens` | `300` |
| `servers.llm_v_temperature` | `0.5` |
| `simulation.actions_likelihood.cast` | `0.0` |
| `simulation.actions_likelihood.comment` | `0.5` |
| `simulation.actions_likelihood.image` | `0.15` |
| `simulation.actions_likelihood.post` | `0.2` |
| `simulation.actions_likelihood.read` | `0.2` |
| `simulation.actions_likelihood.search` | `0.1` |
| `simulation.actions_likelihood.share` | `0.0` |
| `simulation.actions_likelihood.share_link` | `0.3` |
| `simulation.client` | `"YClientWithPages"` |
| `simulation.days` | `30` |
| `simulation.hourly_activity.0` | `0.023` |
| `simulation.hourly_activity.1` | `0.021` |
| `simulation.hourly_activity.10` | `0.021` |
| `simulation.hourly_activity.11` | `0.022` |
| `simulation.hourly_activity.12` | `0.024` |
| `simulation.hourly_activity.13` | `0.027` |
| `simulation.hourly_activity.14` | `0.03` |
| `simulation.hourly_activity.15` | `0.032` |
| `simulation.hourly_activity.16` | `0.032` |
| `simulation.hourly_activity.17` | `0.032` |
| `simulation.hourly_activity.18` | `0.032` |
| `simulation.hourly_activity.19` | `0.031` |
| `simulation.hourly_activity.2` | `0.02` |
| `simulation.hourly_activity.20` | `0.03` |
| `simulation.hourly_activity.21` | `0.029` |
| `simulation.hourly_activity.22` | `0.027` |
| `simulation.hourly_activity.23` | `0.025` |
| `simulation.hourly_activity.3` | `0.02` |
| `simulation.hourly_activity.4` | `0.018` |
| `simulation.hourly_activity.5` | `0.017` |
| `simulation.hourly_activity.6` | `0.017` |
| `simulation.hourly_activity.7` | `0.018` |
| `simulation.hourly_activity.8` | `0.02` |
| `simulation.hourly_activity.9` | `0.02` |
| `simulation.name` | `"simulation"` |
| `simulation.opinion_dynamics.enabled` | `false` |
| `simulation.opinion_dynamics.model_name` | `"bounded_confidence"` |
| `simulation.opinion_dynamics.parameters.cold_start` | `"neutral"` |
| `simulation.opinion_dynamics.parameters.epsilon` | `0.25` |
| `simulation.opinion_dynamics.parameters.mu` | `0.5` |
| `simulation.opinion_dynamics.parameters.theta` | `0.0` |
| `simulation.percentage_new_agents_iteration` | `0.07` |
| `simulation.percentage_removed_agents_iteration` | `0.014` |
| `simulation.slots` | `24` |
| `simulation.starting_agents` | `180` |

