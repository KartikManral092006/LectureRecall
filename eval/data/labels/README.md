# Answer labels

`dev-answers.csv` is written by `python -m eval.answers.run` the first time it runs, and never
overwritten. Delete it only if you want a new sheet and are ready to label it again.

```
eval/data/labels/
├── README.md                  this file
├── dev-answers.csv            answered dev questions to label (committed once labeled)
└── dev-answers-excerpts.md    the cited excerpts and the labeling instructions (not committed)
```

## How to label

1. Open `dev-answers-excerpts.md`, which starts with the three criteria. They are the same
   definitions the judge gets.
2. For every row of `dev-answers.csv`, write `1` (yes) or `0` (no) in `faithful`,
   `citations_correct` and `answers_question`, using only the question, the answer and its cited
   excerpts. `notes` is optional.
3. Do not edit `question_id`, `course`, `question`, `answer`, `citations` or `answer_sha256`. The
   judge validation refuses an answer whose text no longer matches its hash.
4. Label every row before running `python -m eval.answers.validate_judge`, and before looking at
   any judge score. The validation refuses a sheet with an empty label.

A spreadsheet's "CSV UTF-8" export works, as long as it keeps the answer text exactly as it was.
No names, emails or roll numbers in these files.
