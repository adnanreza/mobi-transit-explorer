# inter-tight-names-wght-normal.woff2

Six letters of Inter Tight (š ƛ ə ɬ ʷ ḵ), cut from the extended-Latin file the
`@fontsource-variable/inter-tight` package ships. Two Mobi station names use
them: šxʷƛ̓ənəq Xwtl'e7énḵ Square and qəlɬaləməcən leləm. Serving this 2.7 KB
file in place of the 90 KB original keeps those names in the site's typeface
without the download (spec 051). The weight axis (100 to 900) is kept.

Inter Tight is licensed under the SIL Open Font License 1.1 (`OFL.txt`, copied
from the package). It declares no Reserved Font Name, so a cut-down copy may
keep the name.

To rebuild it, for example after `src/fonts.test.ts` reports a new letter:

```bash
pip install fonttools brotli
pyftsubset node_modules/@fontsource-variable/inter-tight/files/inter-tight-latin-ext-wght-normal.woff2 \
  --unicodes="U+0161,U+019B,U+0259,U+026C,U+02B7,U+1E35" \
  --flavor=woff2 --layout-features='*' \
  --output-file=src/assets/fonts/inter-tight-names-wght-normal.woff2
```

Add the new code point to `--unicodes` and to the `names-subset` rule in
`src/fonts.css`. A letter the typeface does not contain cannot be added; list
it in the test's `NOT_IN_TYPEFACE` set and it will draw in the system font.
