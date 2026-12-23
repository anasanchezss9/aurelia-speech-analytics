# How this build was made with AI

AI worked in two roles: as a build partner (the agent that writes code and operates the
workspace) and as a part of the product (transcription, call analysis, synthetic data,
Genie). In every role the rule was the same: the AI proposes and executes, and every
result is measured before moving on.

## Tools

| Role | Tool | What for |
|---|---|---|
| Coding agent | Cursor with Claude | code for the pipeline, the model, the app and the scripts; workspace operations through the Databricks CLI |
| Operations | Databricks CLI and Asset Bundles, driven by the agent | schema, volumes, jobs, pipeline, endpoint, Lakebase, app |
| Call scripts | `databricks-claude-sonnet-5-5` | the 30 dialogues with ground truth (`sintetico/gerar_roteiros.py`) |
| Call voices | Kokoro-82M (local TTS) | 30 audio calls in telephony format, 8 kHz μ-law (`sintetico/sintetizar.py`) |
| Text transcripts | `databricks-claude-haiku-4-5` | 1,200 calls that the telephony system exports as text (`dados_operacionais/gerar_transcricoes_texto.py`) |
| Transcription in the product | `ai_transcribe` | telephony audio straight into the pipeline's SQL |
| Analysis in the product | `ai_query` with `databricks-claude-sonnet-4-6` and a JSON Schema | problem type, products, numbers and signals from the claim (`pipelines/declarative/03_gold_insights.sql`) |
| Query | Genie | loss-prevention questions over the gold tables (`genie/`) |
| Demo video | recording skill in Cursor, driving Chrome | the video in the README and the one in the presentation |

The model that writes the text transcripts (Haiku) is different from the one that
analyzes them in the gold layer (Sonnet), so the same model does not judge its own text.

## The work cycle

1. **I define the problem and the decisions**: the company, the business question, what
   counts as fraud, what the model may and may not use.
2. **The agent proposes and builds** one step at a time, runs it in the workspace and
   returns the number: word error, accuracy per field, PR-AUC, latency.
3. **I read the number and decide** whether the step stays, changes or goes. No next step
   starts before the previous one is measured.
4. **Each folder gets a README** with the decisions, the numbers and the pitfalls,
   written at the end of the step, while the reason is still fresh.

The pattern that paid off most: **ground truth before prompts**. The 30 synthetic calls
have the right answer, so every change to the gold prompt is measured on every field
(`sintetico/avaliar.py`), not only on the one we meant to fix.

## Requests to the agent, as they were written

Some of the requests that became parts of the build, in the words they were made in
(the originals were in Portuguese):

- *"Could the speech analytics solution be more robust, expanding the scope to add
  Lakebase, Genie and ML?"* — became the plan: a synthetic operational world, an
  end-to-end pipeline, the model, Lakebase and Genie.
- *"Can't you generate the audio synthetically?"* — became the generation of the 30 calls
  with Kokoro, in telephony format.
- *"Upload it to the workspace first and run it with these new audio files."* — became
  the first measurement against the ground truth, which exposed the category error in
  the gold prompt.
- *"Upload the operational data, extend the Lakeflow pipeline, including validation of
  the order number against the consultant's real orders."* — became
  `gold_ligacoes_validadas`.

## Where the AI got it wrong and how it was caught

| What happened | How it was caught | What changed |
|---|---|---|
| The first version of the generator made fraud too easy (PR-AUC 0.89, ROC-AUC 0.97 on a simple model) | `checar_sinal.py`, written to check the data before upload | more noise on the scales, no weighing at the hub on 45% of the boxes, fraud cases that complain little to avoid investigation |
| The gold prompt did not define the categories: the five fraud cases came out as box violations (23/30) | measurement against the ground truth | the same definitions used to write the scripts, now in the prompt: 30/30 |
| The product list, added to fix spelling, made the model return only the line: missing items fell from 21 to 8 in 22 | measurement of every field, not only the one we meant to fix | say what the list is for: 22/22 |
| Splitting the test by position made the PR-AUC swing more than the difference between models, and one round picked the wrong candidate | two consecutive runs with different numbers | split by date, with ties broken by id |
| The script that swapped the original brand for the fictitious one contained the original names | a scan before the first commit | the script stayed out of the repository |
| `CREATE ROLE` through psql created a role that rejected the app's OAuth token | the app could not connect to Lakebase | role created through the API (`databricks postgres create-role`) |

## What was not delegated

- Choosing the problem and the success metric (value in fraud found by the same team).
- The acceptance criteria of each step, and the decision to keep the operational score
  when the full model did not prove a gain.
- What the synthetic data needed to show (the three causes of shortage and the two waves)
  and what it must not contain (no real customer data, no secrets).
- The value narrative, the premises of the business case, and what not to claim.
