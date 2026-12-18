# Limits

What this project does not do, and what its numbers do not show. The numbers are in
[results.md](results.md), the causes of the errors in [error-analysis.md](error-analysis.md).

## What it is not

- **It is not legal advice.** The assistant quotes the law and says what the quotes show. It does
  not know your situation, and it can be wrong. Every answer carries this notice, and a lawyer
  decides what applies to you.
- **A checked quote is not a correct statement.** The validator proves that a quote stands word
  for word in the cited provision. It does not prove that the quote supports the statement
  next to it. A model can attach a real quote to a wrong claim, and the check will pass.
- **The check also rejects some correct wording.** A quote that joins a lead-in and several list
  items is not found as one passage and is dropped, although every piece is real
  ([finding 4](error-analysis.md)).

## The texts

- **As-of date.** The corpus holds the texts in force on 27 November 2026. For the AI Act that
  is the consolidated version of 27 July 2026, which includes the Digital Omnibus on AI, plus the
  Official Journal version for the recitals ([ADR 0003](adr/0003-corpus-version.md)). Later
  amendments are not in it. The answer states the date it used.
- **Consolidated texts have no legal effect.** EUR-Lex says only the texts in the Official
  Journal are authentic. The links in an answer lead to the EUR-Lex page of the cited version.
- **Two regulations only.** The AI Act and the GDPR. Guidelines, case law, national laws and
  harmonised standards are not included, and the assistant cannot tell you what they say.
- **English only.** The texts, the questions and the evaluation are in English. Other languages
  were not tested.

## The evaluation

- **Size.** The test split has 48 questions, 42 of them answerable, and six per category. With
  so few questions only large differences are clear. A category finding rests on very few
  cases. Intervals are in [results.md](results.md).
- **One small local model.** All answers come from a 4-billion-parameter model that runs on a
  laptop (qwen3.5:4b). The results say little about larger models, and the agent in particular
  may behave differently with a model that follows instructions better.
- **The judge.** Nugget recall is rated by a language model. It agrees with hand ratings on 85%
  of the required points (kappa 0.71) and says yes more often. It was calibrated on dev answers
  only, after one revision on the same answers, so that figure is optimistic
  ([ADR 0011](adr/0011-judge.md)).
- **The labels.** The gold references were set by hand against the legal text. Part of the
  labels were drafted with a language model and then checked, as recorded in the
  [labelling guide](../eval/testset/labeling-guide.md).
- **Run once.** The test split was run once, at a fixed commit ([ADR 0012](adr/0012-final-evaluation.md)).
  Defects that the run showed are described and not fixed, so the results describe that
  version. Changes since then are not measured on the test split.
- **The smoke evaluation measures consistency, not quality.** On every pull request it replays
  stored dev answers. It shows that nothing it depends on changed without a new measurement. It
  cannot say whether a new prompt is better ([ADR 0015](adr/0015-ci-and-delivery.md)).

## The service

- **One question at a time.** The service answers one question per request and keeps no
  conversation. Follow-up questions do not see earlier ones.
- **Limits per visitor and per day** protect a free provider quota. They are set by environment
  variables, and when a provider is limited the service answers with a plain message
  ([ADR 0013](adr/0013-api-and-ui.md)).
- **Confidential input.** Questions go to the provider you configure. With an online provider,
  its terms apply, and free tiers may use requests for training. Do not enter confidential
  information. The page says so.
- **Search models differ a little between platforms.** In a container the passages are embedded
  in smaller batches, which changes the vectors by at most 0.0004 per value
  ([ADR 0014](adr/0014-tracing-and-container.md)).
