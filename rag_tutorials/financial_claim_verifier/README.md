# Financial Claim Verifier

An LLM answers **30%** for FY2025 gross margin and cites page 2. Both numbers it used appear on that page. Its arithmetic is correct. Would you accept the answer?

Here is page 2 of the synthetic current filing.

| Metric | Unit | FY2025 | FY2024 |
| --- | --- | ---: | ---: |
| Revenue | USD million | 480 | 500 |
| Cost of goods sold | USD million | 360 | 350 |
| Rebate rate | % | 20% | 15% |

The model picked the FY2024 column. The FY2025 calculation is `(480 - 360) / 480 = 25%`. This tutorial shows how to add a deterministic check after retrieval and generation, even when retrieval found the right page.

## Try the five cases

From this directory, use Python 3.11+ and [uv](https://docs.astral.sh/uv/). Only the initial dependency installation needs network access. The default demo and tests need no model or API key.

```bash
uv sync --frozen
uv run --frozen python app.py
uv run --frozen python -m unittest -v
```

[app.py](app.py) creates two PDFs in memory, reads their text with pypdf and tries five fixed drafts through the same checker used for model output.

| Draft | Outcome | Why |
| --- | --- | --- |
| FY2025 margin is 30% | REJECTED · CELL_MISMATCH | 500 is in the wrong column |
| `(550 - cogs) / 550 * 100` | REJECTED · UNAPPROVED_FORMULA | The draft supplies its own revenue |
| FY2025 margin is 25% | VERIFIED | Current filing, page 2, extracted lines 3 and 4 |
| Margin changed by −5 percentage points | VERIFIED | 25% in the current filing minus 30% in the prior filing |
| Rebate is USD 96 million | VERIFIED | 480 times 20%, with the rate converted once |

## Break a working answer

```bash
uv run --frozen python app.py --task margin --draft margin.json
```

Edit a copy of [margin.json](margin.json). Try switching the printed values to `"500"` and `"350"` and the result to `"30"`. Then restore the original inputs and change only the result to `"30"`. The first case fails during evidence lookup, the second during recomputation. A single draft exits with status 0 on success and nonzero on rejection or input error.

## How the check works

1. **Choose the question first.** In [verifier.py](verifier.py), each task fixes the formula, output unit and the document, row label, fiscal year and unit required for every input. The caller chooses the task.
2. **Ask for a structured draft.** Each input must cite a 1-based PDF page and copy the cell text exactly, including commas, signs and percent symbols. The result is a decimal string in the requested unit. Extra prose and duplicate JSON keys are rejected.
3. **Resolve each cell independently.** A missing or duplicate match blocks verification. For `change`, FY2024 must come from the prior filing even though the current one includes a comparative column.
4. **Recompute using exact fractions.** The checker compares formula text to the task and runs only the task's own Python function. A rate like `20%` becomes `1/5`. Output conversion to percent or percentage points belongs to the task. There is no numerical tolerance or rounding allowance.

To teach a new calculation, add a named task with its own bindings and calculation, then add a correct example and a plausible false answer to [test_verifier.py](test_verifier.py).

## Optional local LLM

With Ollama running and a model already installed, replace the placeholder with a local tag from `ollama list`. Export it in the shell as shown in [.env.example](.env.example). The app does not load a dotenv file.

```bash
export OLLAMA_MODEL=your-local-model-tag
uv run --frozen python app.py --task change --ollama
```

Only `--ollama` sends extracted cells and task instructions to the Ollama endpoint at `127.0.0.1:11434`. Use a local model you trust. The request is limited to 32 KiB, with a 60-second socket timeout and a 64 KiB response limit. The model may produce a rejected draft. Tests mock this HTTP boundary.

## Bring your own small table

```bash
uv run --frozen python app.py --task margin --draft margin.json --current current.pdf
uv run --frozen python app.py --task change --draft change.json --current current.pdf --prior prior.pdf
```

Supply your own PDFs and adjust the draft to match them. For `change.json`, use the four-input draft in `examples()` in [app.py](app.py). The available tasks are `margin`, `change` and `rebate`.

- Use trusted, unencrypted text PDFs, up to 20 pages and 5 MB each. Drafts are limited to 16 KiB.
- Use one table per page with the labels and units shown above. The header starts with `Metric`, `Unit`, then unique `FYyyyy` columns. Use pipes between fields or columns separated by at least two spaces in extracted layout text. Keep rows on one line and omit footers after the table.
- **VERIFIED** means agreement with the uniquely matched *extracted cells* for the selected task. Line numbers refer to extracted text. PDF extraction can lose symbols or misplace columns. The checker cannot validate visual alignment, scanned pages, filing authenticity, arbitrary formulas or surrounding narrative. Review the original page before relying on the answer.
