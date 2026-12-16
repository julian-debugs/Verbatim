# Error analysis

Drafted by a language model from the run files and [error-cases.md](error-cases.md). The check
by the maintainer is pending.

This covers the test split (48 questions, 42 of them answerable), the pipeline (V6) and the
agent (V7). The numbers are in [results.md](results.md). "Holds in" says which runs show a
finding. Where a cause is given as likely, no experiment here tests it.

## Findings

### 1. The agent often runs into its step limit

The agent ends at the limit of six tool calls on 18, 19 and 19 questions in the three
repetitions. In the first repetition:

| Gold references among the fetched passages | Questions |
| --- | --- |
| All | q013, q025, q026, q037, q045, q057, q061 |
| Some | q015 (2 of 6), q041 (4 of 5), q053 (1 of 2), q060 (2 of 3), q062 (1 of 2) |
| None | q002, q018, q019, q039, q059 |
| Question cannot be answered | q050 |

Where V6 answers and the agent stops at the limit, there are two causes, about equally often:

- **The agent does not stop** although it has all gold references: q025, q026, q037. On q026 it
  fetched `Art. 4(11)` with its second call and asked for it again later. The pipeline answers
  all three from one search.
- **The agent's own queries miss the passage** that one search of the pipeline finds: q002,
  q018, q019, q039. The pipeline cites the gold reference on all four.

The step limit is where most of the agent's refusals happen, and with them the main part of why
it gets the abstention right less often than the pipeline. It also needs more than twice the
time and about ten times the input tokens.

Holds in: all three repetitions. q007 is in the first group of the table in repetitions 2 and 3.

### 2. False premises are refused, not corrected

The pipeline and the agent refuse all six questions with a false premise: q013, q053, q055,
q056, q057, q058. The prompt of the pipeline asks to say what is wrong and cite what the law
provides.

For the pipeline, q056 and q057 are retrieval misses. On q013, q053, q055 and q058 all gold
references were among the passages and the model still declared the question unanswerable.
Likely, the small model reads "the sources give no basis for why this is so" as "the sources
give no basis for an answer".

Holds in: V6 and all three repetitions of V7.

### 3. Questions in everyday words miss the decisive passages

All five questions that ask for advice on a described situation are retrieval misses of the
pipeline: q015, q059, q060, q061, q062. It refuses q015, q060 and q062. It answers q059 and
q061 from passages beside the point, q061 with duties for high-risk systems towards deployers
instead of the duty to tell users of a chatbot.

The six questions on the risk class describe situations too, and there the pipeline found the
gold reference every time (q007, q035, q036, q037, q038, q039). The points of `Annex III` and
`Art. 5` name the use itself, such as filtering job applications or triaging emergency patients.
The advice questions turn on general provisions, such as those on scope, roles, conformity
assessment and transparency. Likely, these share few words with "our start-up" or "we fine-tune
an open model". The agent, which writes its own search queries, fetched all gold references for
q061 but did not answer (finding 1).

Multi-step questions show a weaker form of this: the pipeline had only part of the gold
references for q041 (2 of 5), q042 (1 of 4) and q045 (1 of 3) and refused all three.

Holds in: V6.

### 4. The citation check removes real wording that spans list items

The check rejects 7 of 123 quotes of the pipeline: six on q020 and one on q064. All 7 consist of
text that is in the cited provision, but join a lead-in sentence and list items into one quote,
often with the labels "(1)(a)" in between. The check wants one continuous passage from the text
without labels.

The effect is worst on q020. The answer had seven statements, among them the six principles of
`Art. 5(1) GDPR`. Six were removed and the sentence on accountability from `Art. 5(2)` is all
that is left, so the question is tagged as wrong source and missing points.

The agent shows the same pattern (q010, q024, q036, q044). On q036, the social scoring
question, both quotes from `Art. 5(1)(c)` are removed in the first repetition. What remains lists
high-risk uses from `Annex III` and a recital saying that social scoring should be prohibited,
without the prohibition itself. Of the 19 quotes rejected across the three repetitions, 16 are of this kind.
The other three are one quote with a word added (q042, in two repetitions) and one cited under
the wrong subpoint (q033).

The tag "invented quote" in the error cases therefore does not mean invented text for V6 and V7.
In this run, the check caught no made-up wording of the pipeline. Its measured cost is the small
loss in citation recall and nugget recall against the same answers without the check.

Holds in: V6 (q020, q064) and V7.

### 5. A verified quote need not support its statement

The check shows that the words are in the law, not that they support the statement.

- q029 (V6): a correct quote from `Art. 113(b)` carries the claim that AI literacy applies from
  2 August 2025. It applies from 2 February 2025 (`Art. 113(a)`), a passage that was not
  retrieved.
- q030 (V6): the date is right, but the quotes come from a recital and `Art. 113(a)`, not from
  `Art. 113(b)`.
- q033 (V7, first repetition): the answer gives two dates for the same obligations, one of which
  belongs to Annex III systems.

### 6. Without search the model does not quote the law

V0 proposes 96 quotes. None of them occurs word for word in any provision of either act, also
when a quote is split at list labels as in finding 4 and each piece is looked up on its own. Some
content is right without a valid quote (q034, the date of application of the GDPR), some is
wrong: the dates on q005, q030 and q033, and the maximum fine on q018. This is what the check is
there to stop.

Holds in: V0.

## Search

- BM25 is behind hybrid search on all three measures, and behind dense search on mrr@10 and
  ndcg@10. Hybrid and dense search are not clearly different.
- Chunks that follow articles and paragraphs do better than chunks of fixed length on mrr@10 and
  ndcg@10. The gap is smaller than on the dev split, and on recall@10 it is not clear. The window
  length was chosen after a look at the dev numbers.
- The reranker is not clearly better than hybrid search alone on the test split, while it takes
  about 2 seconds per query instead of a few milliseconds. On the dev split it was ahead on
  mrr@10 and ndcg@10.

## Open point on the test set

q048 asks what future guidelines will say and is marked as not answerable. The pipeline answers
with what `Art. 6(5)` says they must contain, which can be read as a partial answer. It is
counted as a missed abstention. The test set is unchanged.

## Limits

- One small local model generates all answers. The findings may not carry over to larger ones.
- The tags come from rules. Missing points and unsupported statements come from a judge whose
  agreement was measured on dev answers only (ADR 0011).
- With 6 questions per category, a category finding rests on very few cases.

## Next steps

None of these is applied. The test split has been used, so a claim that a change helps needs
questions that played no part in finding the problem.

- Let the check accept a quote that joins a lead-in and list items if every piece is verbatim.
- Give the model an explicit output for "the premise is wrong" instead of only answerable or not.
- Make the agent answer from what it has when the step limit is reached, and block repeated calls.
- Rewrite everyday questions into legal terms before the search.
