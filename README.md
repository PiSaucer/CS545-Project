# PyPI Package Version Adoption Research

**COSC 545 - Fundamentals of Digital Archeology**\
University of Tennessee, Knoxville Fall 2026

> **Research question:** How quickly do observed PyPI downloads shift from older package versions to newer versions after a release?

This project examines software release adoption using download traces from the [Python Package Index (PyPI)](https://pypi.org/). Rather than assuming users upgrade immediately, we track the proportion of downloads attributed to different versions over time and investigate how long older releases remain in circulation.

The study covers four widely used Python packages: **NumPy, Transformers, Cryptography, and Pandas**. It combines SQL queries against public BigQuery data with Python analysis, CSV exports, and visualizations.

**Important:** Here, *adoption* means **share of observed PyPI downloads**, not unique users, successful installations, or actual package usage.

## Team and Packages

| Researcher                           | Package                                                |
| ------------------------------------ | ------------------------------------------------------ |
| [Alan Saucer (asaucer)](asaucer/)    | [NumPy](https://pypi.org/project/numpy/)               |
| [Casey Collins (ccolins)](ccolins/)  | [Transformers](https://pypi.org/project/transformers/) |
| [Greyson Wright (gwright)](gwright/) | [Cryptography](https://pypi.org/project/cryptography/) |
| [Hari Naicker (hnaicker)](hnaicker/) | [Pandas](https://pypi.org/project/pandas/)             |

Each researcher maintains their own code and data in their respective subdirectory.

## References

* [Google BigQuery PyPI public dataset](https://console.cloud.google.com/marketplace/product/gcp-public-data-pypi/pypi)
* [Project proposal](reports/proposal.pdf)

---

*Developed as a course research project for COSC 545: Fundamentals of Digital Archeology at the University of Tennessee, Knoxville.*
