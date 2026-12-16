# 0011 Judge for answer quality

- Status: accepted
- Date: 2026-12-15

## Context

Phase 6 measures two things that no string comparison can decide: whether an answer states the
required points of a question, and whether the quoted passages support the statements that cite
them. The citation validator proves that a quote exists in the cited provision, not that it
supports the statement. A language model rates both. A model that rates answers of its own
family tends to favour them, and the local generator is a Qwen model (ADR 0008).

## Decision

- The judge is an online model of another family than the generator. The first one is
  `gemini-3.5-flash-lite` through the OpenAI compatible endpoint of Google, which the client of
  ADR 0008 already speaks. No new dependency. The free tier of `gemini-3.6-flash` allows 20
  requests a day, which a full evaluation exceeds. `gemini-3.5-flash-lite` allows 500 a day and
  15 a minute. The limits are those shown in AI Studio in December 2026 and can change.
- Gemini is asked to think little (`reasoning_effort` low), because its thinking counts against
  the token limit and a verdict is short. A provider that is limited or busy is asked again
  after a pause, a fixed number of times. Then the run fails and is repeated, and verdicts that
  arrived are in the cache.
- The judge has its own provider chain, `VERBATIM_PROVIDERS_JUDGE`. It has no default, and it
  refuses `ollama`. When the provider is limited, the run fails and is repeated later. It never
  falls back to the generator.
- One call per answer returns a verdict for every required point (stated or not) and every
  statement (supported by its quoted passages or not), as JSON under a fixed schema. Temperature
  is 0. A verdict that is cut off, unreadable or of the wrong length is an error and never a
  guess.
- Each verdict needs evidence, and the parser enforces it. A required point counts as stated
  only if the judge names statements of the answer that state it. A statement counts as
  supported only if the judge names no part of it that the quotes leave out. The answer comes
  before the required points in the prompt.
- The judge sees the question, the required points, and each statement with the quotes that
  passed the validator. It does not see the full provision and it does not use its own
  knowledge of the law. A statement without a quote is unsupported.
- Abstentions need no call: no point is stated and nothing is claimed. Recall counts them as 0,
  faithfulness leaves them out.
- Verdicts are cached on disk (`eval/judge/cache`, committed), so a repeated run needs no key
  and gives the same file. The result records the model name that the provider reports, not
  only the configured one, because providers redirect old model names.

## Calibration

- Up to 30 answers are drawn from the dev answers of the pipeline and the agent, spread over
  the categories with a fixed seed. Only answers with statements to an answerable question
  qualify, because abstentions and runs that hit the step limit need no judge. The 16 dev
  questions give 19 such answers (11 of the pipeline, 8 of the agent), and all 19 are rated.
  That makes 62 ratings of required points and 86 ratings of statements.
- The maintainer rates the same items as the judge (every required point and every statement)
  without seeing a verdict (`make judge-label`).
- `make judge-calibration` writes `docs/judge-calibration.md`: raw agreement, the number of
  positive ratings of both sides and Cohen's kappa, separately for points and statements.
  Mostly positive ratings make kappa low or undefined, so the counts are reported with it.
- If the prompt is revised after the first comparison, the count of revisions is raised in
  `prompt.py` and appears in the report. A prompt tuned on the same ratings that it is then
  measured on looks better than it is.

## Result of the calibration

19 answers, `gemini-3.5-flash-lite`. The revision column is the current prompt and schema.

| Rating | Items | First version | After one revision |
| --- | --- | --- | --- |
| Required point stated: agreement, kappa | 62 | 71 %, 0.45 | 85 %, 0.71 |
| Statement supported: agreement, kappa | 86 | 84 %, 0.11 | 85 %, 0.20 |

- The first version rated points as stated that no statement of the answer contained, in one
  answer all 11 of 11 with 5 statements. The revision asks for the statements that state a
  point and puts the answer first. Both changed together, so their effects are not separated.
- After the revision the judge still says yes more often than the human rating, on points (33
  against 26 of 62) and much more on statements (84 against 71 of 86).
- There is one revision. A further one against the same ratings would fit the prompt to these
  19 answers.

So nugget recall is reported with the agreement above and tends to be too high. Faithfulness is
not reliable with this judge: it finds 2 of the 15 statements that the human rating calls
unsupported. It is reported as an upper bound and is not used to compare variants.

## Alternatives considered

| Option | Pros | Cons |
| --- | --- | --- |
| Same local model as judge | No key, no limits | Rates its own family, small model, weak judgement |
| Separate calls per point and per statement | Simpler prompt | Many more calls against free-tier limits |
| Judge with the full cited provision | More context for the support check | Longer prompts, and it hides that a short quote may say less than the statement |
| No judge, deterministic checks only | Fully reproducible | Cannot decide whether a statement is right or complete |

## Consequences

- The judge is not ground truth. Its agreement with the human ratings is measured and stated.
- The agreement after the revision is measured on the answers that led to the revision, so it
  is optimistic.
- The calibration covers the dev answers. The results on the test split rest on that agreement
  and are no more reliable than it.
- The free tier of the provider has limits that can change. A limited run is repeated, and
  cached verdicts are not requested again.
- A change of the judge model, the prompt or the schema changes the cache key and needs a new
  calibration.
