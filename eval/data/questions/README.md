# Retrieval evaluation questions

Real student questions for `python -m eval.retrieval.run` (dev) and
`python -m eval.retrieval.final` (test). Two files, split once and never changed afterwards:

```
eval/data/questions/
├── README.md     this file
├── dev.csv       about 40% of the questions; everything is tuned on these
└── test.csv      about 60%; used only by eval.retrieval.final, once
```

## Format

UTF-8 CSV with exactly this header (a spreadsheet's "CSV UTF-8" export works):

```
question_id,question,course,lecture,start_seconds,end_seconds
q001,semaphore kya hai,CS-OS-2026,12,14:32,15:10
q002,What is the difference between paging and segmentation?,CS-OS-2026,7,1:02:05,1:04:00
q002,What is the difference between paging and segmentation?,CS-OS-2026,8,0:30,2:15
q003,डेडलॉक से कैसे बचें,CS-OS-2026,15,872,931.5
q004,How does a blockchain reach consensus?,CS-OS-2026,not_covered,,
```

- `question_id`: any text, unique across **both** files. Never reuse an id.
- `question`: as the student asked it, in English, Hindi or Hinglish, at most 500 characters.
  Put it in double quotes if it contains a comma.
- `course`: the course code used with `npm run create-course`.
- `lecture`: the lecture number in that course, or `not_covered` when no lecture answers it.
- `start_seconds`, `end_seconds`: where the answer is in the lecture, in seconds (`872`,
  `931.5`), minutes:seconds (`14:32`) or hours:minutes:seconds (`1:02:05`). Leave both empty
  for `not_covered`.
- An answer given in several places gets one row per place, with the same id, question and
  course (q002 above). A search result counts as correct if it overlaps any of them.

No names, emails or roll numbers anywhere in these files.

## Rules

- Split once, at random, before looking at any result. Questions never move between the files.
- The same question must not be in both files, even with different capitals or punctuation.
  The validator checks ids and text.
- Use only lectures listed in `docs/permissions.md`.

## Language

Results are broken down by the question's language, detected by a rule
(`eval/retrieval/language.py`, DECISIONS 049): only Devanagari letters is Hindi; Devanagari
and Latin letters together is Hinglish; only Latin letters is Hinglish if a word is a common
Hindi word (kya, hai, kaise, ...), otherwise English. Check the labels on your questions with
`--languages` below.

## Commands

From the repository root, with `.env` loaded:

```bash
python -m eval.retrieval.validate --languages
python -m eval.retrieval.build_chunks --course CS-OS-2026 --chunk-configs 30s_overlap5s,60s_overlap5s
python -m eval.retrieval.run
```

`validate` checks both files: format, existing courses and lectures, ranges inside the lecture,
and no question in both files. `run` validates first and stops if anything is wrong.
