# Cryptography — Overleaf Integration

## Add the results subsection

The main report must load `graphicx`, `float`, `needspace`,
and `placeins` in its preamble.

Place `cryptography_section.tex` beside the main report
`.tex` file, and copy the two final PDF figures into its
`figures/` directory.

Immediately after the NumPy subsection, before Section 7:

```latex
\clearpage
\input{cryptography_section}
\FloatBarrier
```

## Team Contributions

Replace the existing Greyson Wright TODO with:

```latex
\item \textbf{Greyson Wright (Cryptography):} Analyzed 214 days of PyPI download activity across eight stable Cryptography releases using Python and Google BigQuery. Implemented data collection and validation procedures, calculated release adoption metrics and thresholds, and generated comparative visualizations. Examined adoption trends, release supersession, and continued downloads of older versions. Documented limitations and retained analysis artifacts for reproducibility.
```
