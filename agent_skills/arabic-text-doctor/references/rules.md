# Rule catalogue

All rules ignore fenced code, inline code, URLs, e-mail addresses, HTML tags,
and Markdown link targets. Severity `warn` means the text is usually wrong;
`info` means it is often a style choice.

| Rule | Severity | Auto-fix | What it finds |
|------|----------|----------|---------------|
| AR001 | warn | yes | Characters in the Arabic Presentation Forms blocks (U+FB50-FDFC, U+FE70-FEFE, except the ornate parentheses U+FD3E/U+FD3F) |
| AR002 | warn | yes | Persian/Urdu letters U+06CC, U+06A9, U+06BE, U+06C1 |
| AR003 | info | yes | Tatweel U+0640 between two Arabic letters |
| AR004 | warn | yes | Zero-width space U+200B, BOM U+FEFF inside text, soft hyphen U+00AD |
| AR005 | warn | no | Bidi embedding/override/isolate controls U+202A-202E, U+2066-2069 |
| AR006 | info | with `--digits` | Western, Arabic-Indic and Persian digits mixed in one document |
| AR007 | warn | yes | `,` `;` `?` after an Arabic word on an Arabic-dominant line |
| AR008 | info | yes | Whitespace before `،` `؛` `؟` |
| AR009 | info | yes | `،` `؛` `؟` directly followed by an Arabic letter |
| AR010 | info | no | An Arabic letter repeated four or more times |
| AR011 | warn | yes (duplicates) | Diacritic with no base letter, or the same diacritic twice in a row |
| AR012 | info | no | Arabic letter directly touching a Latin letter or digit |

## Why each rule exists

- **AR001.** PDF extraction and old fonts emit isolated, initial, medial and
  final glyph codes instead of base letters. They render, but do not match
  searches, regexes, or tokenizers. Unicode marks them as compatibility
  characters; NFKC (UAX #15) maps each to the base letter (for the harakat forms U+FE70-FE7F the extra space NFKC inserts is dropped). U+FDFD (the
  basmala ligature) and the ornate parentheses U+FD3E/U+FD3F are real
  punctuation and are left alone. Lam-alef ligatures expand to two letters, so
  the text gets one character longer.
- **AR002.** Farsi yeh and keheh look almost identical to Arabic yeh and kaf
  in many fonts. Keyboards and models sometimes emit them. False positive:
  genuine Persian or Urdu text; pass `--ignore AR002`.
- **AR003.** Tatweel stretches a word for decoration. It changes the string
  without changing the word, so exact match and deduplication fail. False
  positive: deliberate titles and logos. Tatweel between an Arabic letter and a
  Latin letter (`بالـPython`) is a common convention and is not flagged by
  AR003.
- **AR004.** Zero-width characters are invisible, split words for search, and
  are a common leftover of copy from web pages.
- **AR005.** Embedding and override controls reorder displayed text without
  changing the stored order (the "Trojan Source" class of problems, UAX #9).
  Never remove them automatically: isolates are sometimes used correctly.
  Left-to-right and right-to-left marks (U+200E, U+200F, U+061C) are
  intentional and are not reported.
- **AR006.** Both Western (`0-9`) and Arabic-Indic (`٠-٩`) digits are valid
  Arabic. Mixing them in one document is inconsistent. Tokens that contain Latin
  letters (`GPT-4`, `v2`) keep their digits and are not counted.
- **AR007.** On a line that is mostly Arabic, `,` `;` `?` should be `،` `؛` `؟`.
  The check only fires when the mark follows an Arabic letter and is followed by
  whitespace or end of line, so URLs and query strings are safe.
- **AR008/AR009.** Arabic punctuation attaches to the preceding word and is
  followed by a space.
- **AR010.** Often shouting or noise (`كااااف`). May be deliberate in chat text;
  report only.
- **AR011.** Orphan harakat appear after bad extraction or bad concatenation.
- **AR012.** `الAPI` or `v2وهو` can display in a surprising order because the
  Latin run reorders. Add a space, a hyphen, or a tatweel after the Arabic
  prefix. Report only, since the right choice depends on the sentence.

## Not covered

Spelling, grammar, hamza and alef spelling variants, tashkeel correctness,
dialect, tone, terminology, and layout direction in CSS or UI code.

## References

- Unicode Standard Annex #9, Bidirectional Algorithm: https://www.unicode.org/reports/tr9/
- Unicode Standard Annex #15, Normalization Forms: https://www.unicode.org/reports/tr15/
- Arabic code chart: https://www.unicode.org/charts/PDF/U0600.pdf
- Arabic Presentation Forms-A chart: https://www.unicode.org/charts/PDF/UFB50.pdf
- Arabic Presentation Forms-B chart: https://www.unicode.org/charts/PDF/UFE70.pdf
