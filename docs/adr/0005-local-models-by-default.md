# 0005. Local models by default, hosted models by configuration

- Status: accepted
- Date: 2026-12-08

## Context

Anyone should be able to clone and run Lumen with no API key and no cost. The hosted demo
has a hosted-LLM budget of at most $1 a month.

## Decision

Every model dependency sits behind a protocol (`Embedder`, `Reranker`, `ChatModel`).
Ollama is the default implementation. Claude and OpenAI-compatible APIs are selected with
environment variables. The hosted demo runs in showcase mode: replayed sample runs,
cached answers, rate limits, and a hard daily spend cap.

## Consequences

- Local graph extraction is slow on CPU. Sample documents ship with prebuilt indexes.
- Provider implementations share contract tests, so switching providers is low risk.
