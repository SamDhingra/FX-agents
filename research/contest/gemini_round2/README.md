# Gemini's second set (received Dec 25 2026, committed word for word before any data is read)

Byte-for-byte copies; only the file names were changed to the ones the submission uses. The Python is reference code only:
it is read, never run. Claude reimplements each rule from `submission.md`; the reference code settles ambiguity.
Strategy 4 (`macro_yield_drift.py`) can't run as received (line 115 uses `wb` before it exists) and needs a release
calendar. Gemini confirmed the fix; it is registered in `PREREGISTRATION_S4_2026-12-26.md`.

```
51c36258a81d586cce4fd37035c23ff128b3899773f039c96817fdf6c4f36e88  submission.md
df6f741575ecbe862965a5db0bc7d5171856f184d5ed1ac4f278f54789dc5ce3  wmr_fix_rev.py
2bf9c8b80bdb3107345a6a15fd9a1bf07b5d91d7d2a0e15facdc2f14f92c2508  lbma_bond_rev.py
38a7d118e6dd9bf9479d8524874162261f9e261d8e2419f4cc8bf8344be0635b  xetra_moc_pair.py
2cbea29cb5dfddbebbd314a3509f4b26cdd0d112e0387d7f27a373051b8e3df5  macro_yield_drift.py
```

Added Dec 26 2026: Gemini's reply (line 115 confirmed, the release list for strategy 4, one change to strategy 3).
`addendum.md` is the text of the .docx, converted.

```
08329501f4ebe55f0e423c088f339463d6dd9ba7d2f51a316f624dee03bc53dc  addendum.docx
```
