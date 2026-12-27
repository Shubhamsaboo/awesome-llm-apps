# Advanced Hybrid RAG with Page Citations

## Overview

This example combines BM25 retrieval with TF IDF vector retrieval, merges both rankings with reciprocal rank fusion, and reranks the result with phrase and coverage features. Every chunk keeps its source name and page number, so each answer can cite the exact page that supports it.

The existing local hybrid search example in this repository focuses on local keyword and vector search with reranking. This example takes a different angle. It shows how to check the evidence before answering, how to measure retrieval and citation quality, and how to refuse when the evidence is weak or contains instruction like text.

It runs with the Python standard library and needs no key for the default extractive answer. Model generation is optional and only turns on when you set an API key in your own environment.

## Features

* BM25 ranking for exact terms and rare words
* TF IDF vector ranking with cosine similarity
* Reciprocal rank fusion to merge both rankings
* Reranking with phrase matches and question term coverage
* Page citations in every supported answer
* Guardrails that flag instruction like document text and exclude it from evidence
* An abstention response when trusted evidence is missing or coverage is low
* Citation validation for optional model answers
* Evaluation for recall, mean reciprocal rank and citation accuracy
* Custom documents through a JSONL file with source, page and text fields
* Unit tests that run with the standard library test runner

## Tech Stack

* Python 3.10 or newer
* Python standard library
* Optional OpenAI chat completions API for generated answers

## Getting Started

### Prerequisites

You need Python 3.10 or newer. No package installation is required because the example uses only the standard library.

### Installation

```bash
cd rag_tutorials/advanced_hybrid_rag_citations
python3 -m pip install -r requirements.txt
```

The requirements file is intentionally empty of packages. It stays in the project so the setup matches the other examples and so future dependencies have a clear home.

### Configuration

Copy the example environment file only if you want generated answers.

```bash
cp .env.example .env
```

Then set your own key in `.env`. Never commit that file.

```text
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4o-mini
OPENAI_TIMEOUT_SECONDS=30
```

Leave the key empty to use the extractive answer. The app reads `.env` from the current working directory and never prints the key.

### Usage

Ask the sample documents a question.

```bash
python3 app.py "How long do refunds take after approval?"
```

Example output:

```text
Refunds are issued to the original payment method within ten business days after approval. [handbook.pdf p. 2]

Evidence
[handbook.pdf p. 2] bm25=3.695 vector=0.437 rerank=1.175 coverage=0.50 trusted
```

Run the evaluation cases.

```bash
python3 app.py --evaluate
```

Example output:

```json
{
  "recall_at_k": 1.0,
  "mean_reciprocal_rank": 1.0,
  "citation_accuracy": 1.0
}
```

Run the tests.

```bash
python3 -m unittest -v
```

Use your own chunks by creating a JSONL file. Each line needs a source name, a page number and the chunk text.

```json
{"source": "guide.pdf", "page": 4, "text": "The warranty covers parts and labor for two years."}
```

```bash
python3 app.py --documents documents.jsonl "What does the warranty cover?"
```

## Project Structure

```text
advanced_hybrid_rag_citations/
├── app.py
├── test_app.py
├── README.md
├── requirements.txt
└── .env.example
```

## How It Works

1. Each chunk stores a source name, a page number and text.
2. BM25 scores chunks for exact term matches.
3. TF IDF vectors score chunks with cosine similarity.
4. Reciprocal rank fusion merges the two rankings without needing the raw scores to share a scale.
5. Reranking adds credit for exact phrases and for covering more of the question terms.
6. Chunks with instruction like text are flagged and removed from the evidence used for answering.
7. The app abstains when no trusted chunk covers enough of the question.
8. Without a key, the answer is the best supported sentence plus its page citation.
9. With a key, the model must cite pages from the evidence. Answers with missing or unknown citations are rejected and the extractive answer is used instead.
10. Evaluation checks whether the expected page is retrieved, where it ranks, and whether the final answer cites that page.

## Limitations

TF IDF vectors are a small and transparent stand in for embedding vectors. They are useful for learning the hybrid pattern, but they do not capture meaning the way a trained embedding model can. The guardrail patterns are also a starting point rather than a complete defense. Real systems should add stronger document handling, access control, logging and evaluation with cases from their own data.

## Contributing

Contributions are welcome. Please keep changes focused, add or update tests for behavior changes, and run the unit tests and evaluation command before opening a pull request.

## License

This project follows the license of this repository.
