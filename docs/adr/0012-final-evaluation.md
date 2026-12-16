# 0012 Variants and the final run on the test split

- Status: accepted
- Date: 2026-12-16

## Context

Phase 6 ends with one table that compares the variants, with intervals, and an error analysis.
The test split (`test.jsonl` and `test2.jsonl`, 48 questions, 42 of them answerable) has not
been used so far. A result on it means something only if the system was fixed before and is not
changed after.

## Decision

### Variants

| Variant | Setup | Measured |
| --- | --- | --- |
| V0 | The model answers from memory, with the same JSON format. Scored unchecked, the validator only judges its quotes | Answers |
| V1 to V4 | BM25, dense, hybrid, hybrid with reranker | Search only |
| V5 | V4 on chunks of fixed length | Search only |
| V6 | The pipeline, shown with and without the citation check | Answers |
| V7 | The agent, three repetitions | Answers |

- V1 to V5 are compared on retrieval metrics. They differ only in the search, and without the
  language model the comparison has no noise from it.
- V5 windows run over the text of an act across paragraphs and articles, carry only the name of
  the act and overlap by a fifth. A window is as long as the mean structured chunk, so that the
  ten results of both variants hold about as much text. A first version used the median, which
  is shorter; it was changed after a look at the dev numbers. A window covers a gold reference
  if it holds text of it.
- V0 is scored on everything the model claimed. With the check applied, an answer without a
  verified quote would count as refused and there would be nothing to compare.
- "V6 without the citation check" is computed from the same model output as V6: every claim with
  every citation, also those the validator rejects. It needs no further call.
- Each agent repetition has its own cache, otherwise it would replay the first one. The plain
  pipeline and V0 run once.

### Measures

- Every number is a mean with a 95 percent bootstrap interval. Variants are compared question by
  question (paired bootstrap). The agent enters a comparison with its mean over the repetitions.
- Statements supported is shown as an upper bound and is not compared between variants (ADR
  0011). Nugget recall is shown with the agreement of the judge.
- Time and tokens are recorded with each model call and kept in the cache, so a replay reports
  those of the original call. The search time of a run is not part of them.
- The risk class is not measured separately, the test set has no field for it.

### Protocol for the test split

1. All code and prompts are developed on the dev split.
2. They are committed. This commit is the state that is measured.
3. `make eval-test` runs the test split once. Each step replays from its cache, so a run that
   stops is started again with the same command.
4. Nothing that affects an answer, a search, a metric or the judge is changed afterwards. A
   defect that shows is described with the results. A crash may be fixed if the fix does not
   change any stored answer, and is described as well.

The run of 16 December 2026 measured commit `05c4307`. Its results were added in the next commit,
without a change to code or prompts.

### Error analysis

Each question is tagged by rules (`docs/error-cases.md`): retrieval miss, wrong source,
invented quote, date error, unnecessary abstention and others. The conclusions in
`docs/error-analysis.md` are drafted by a language model from these cases and checked by the
maintainer. Every finding names the questions it rests on.

## Alternatives considered

| Option | Pros | Cons |
| --- | --- | --- |
| Answers for V1 to V5 too | Shows how search quality carries over to answers | Model noise on top of the search, so the comparison no longer isolates the search |
| Fixed windows within one article | Keeps titles as context | Still uses the legal structure, which is what V5 is meant to remove |
| Test questions used during development | More data for tuning | No untouched questions left, results too good |
| Error analysis without a model | No model in the conclusions | Rules say where an answer fails, not why |

## Consequences

- With 42 answerable questions only large differences are clear.
- The generator is one small local model. The results compare the variants with this model and
  say little about larger ones.
- The judge was calibrated on dev answers of the pipeline and the agent. For V0, whose
  statements have no verified quotes, and for the test split its agreement is not measured.
- The conclusions drafted by a model can favour explanations that sound right. The question ids
  make each one checkable.
