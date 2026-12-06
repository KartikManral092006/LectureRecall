# Transcription evaluation clips

Hand-transcribed clips for `python -m eval.asr.run`. Only the files listed here are committed:
audio and reference text are lecture content and are git-ignored.

## Files

One audio file and one reference text file per clip, with the same name:

```
eval/data/asr/
├── README.md              this file (committed)
├── os-03-1412.wav         audio: .wav, .mp3, .m4a, .flac, .ogg or .mp4 (ignored)
└── os-03-1412.txt         what is said in the clip, UTF-8 (ignored)
```

A useful naming pattern is `<course>-<lecture>-<start seconds>`, so a clip can be found again in
its lecture. Every clip must come from a lecture listed in `docs/permissions.md`.

## Transcription rule for Hindi words

Written by the owner. Describe the one rule followed in every reference, for example: "Hindi
words in Roman script, spelled the way they are usually typed (hai, nahin, samajhte); English
words, including technical terms, in normal English spelling; numbers as spoken."

Rule: *(fill in)*

## What the evaluation does with the references

Both the reference and the model's transcription are lowercased and stripped of punctuation
(WER before script normalization), then also romanized with `ai_service/romanize.py` and
spelling-folded (WER after script normalization). See DECISIONS.md, 032 to 037.
