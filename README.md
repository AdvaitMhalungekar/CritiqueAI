---
title: CritiqueAI
emoji: 🔍
colorFrom: indigo
colorTo: purple
sdk: docker
pinned: false
license: mit
short_description: Multi-Agent AI Pull Request Code Reviewer
---

# CodeReviewBot — Agentic GitHub PR Reviewer

CodeReviewBot is an agentic, polyglot GitHub Pull Request reviewer built using **LangGraph** (for orchestration) and **LangChain** (for LLM integration). It ingests a GitHub PR, detects programming languages, runs parallel specialized review agents (using native linters/parsers when available, and falling back to LLM-based reasoning when not), synthesizes all findings into a prioritized review, and posts inline comments directly to the PR.

---

## Key Features

1. **Orchestrated Parallel Topology**: Multi-agent fan-out/fan-in topology via LangGraph. Four agents (Security, Performance, Style, and Test Coverage) analyze the code in parallel.
2. **Polyglot Design**: First-class support for Python, JavaScript, TypeScript, Go, and unknown/fallback languages.
3. **Deterministic Tooling Hierarchy**: Uses native tools (Ruff, ESLint, Go vet, Staticcheck, Semgrep) where possible, falling back to LLM analysis for unsupported environments or files.
4. **Structured Review and Prioritization**: Findings are sorted by a strict severity rubric (Critical > High > Medium > Low > Info) and deduplicated.
5. **Intelligent Escalation Loop**: If the Synthesis node detects a Critical finding with Low confidence (e.g., a potential security issue), it triggers an escalation loop to re-run the security scan with a stricter rule config (up to 2 iterations before hard-stopping).
6. **PR Review Poster**: Maps comments precisely to changed lines in the diff using `unidiff` and submits them as a single cohesive review block using the GitHub REST API.

---

## Architecture

```
                    ┌─────────────────────┐
                    │   Ingestion Node     │
                    │  (PyGithub + unidiff)│
                    └──────────┬──────────┘
                                ↓
                    ┌─────────────────────┐
                    │  Triage/Router Node  │
                    │ (language_profiles)  │
                    └──┬───┬────┬─────┬───┘
                       │   │    │     │  (parallel fan-out)
               ┌───────┘   │    │     └───────────┐
               ↓           ↓    ↓                 ↓
           Security    Performance  Style      Test Coverage
            Agent        Agent      Agent         Agent
               └───────┐   │    │     ┌───────────┘
                        ↓  ↓    ↓     ↓  (fan-in)
                    ┌──────────────────┐
                    │ Synthesis Node   │
                    │  (dedup + rank)  │
                    └────────┬─────────┘
                              ↓
               [Conditional Edge: escalation?]
               ↙ needs_escalation=True            ↘ False
     ┌──────────────┐                    ┌──────────────────┐
     │ Escalation   │◄──── loop ────────┤ Comment Mapper   │
     │ Node (≤2x)   │                    │    Node          │
     └──────────────┘                    └────────┬─────────┘
                                                  ↓
                                         ┌──────────────────┐
                                         │ GitHub Review    │
                                         │ Poster Node      │
                                         └──────────────────┘
```

---

## Requirements and Installation

### 1. Prerequisites
Ensure you have the following installed on your system:
- Python 3.11+
- Node.js & `npx` (for ESLint)
- Go toolchain (for `go vet`)
- `semgrep` CLI (optional, can be installed via pip)
- `ruff` CLI (optional, can be installed via pip)

### 2. Setting Up Virtual Environment
Clone the repository and install the dependencies:
```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Environment Variables
Copy `.env.example` to `.env` and fill in your API keys:
```bash
cp .env.example .env
```
Key configuration settings in `.env`:
- `GITHUB_TOKEN`: Required to fetch and post PR reviews.
- `GROQ_API_KEY`: Required for Llama-3.3-70B model inference (default).
- `GOOGLE_API_KEY`: Required if using Gemini Flash.
- `LLM_PROVIDER`: Set to `groq` or `gemini`.

---

## Usage

Run the bot directly via the CLI:

```bash
python main.py --pr-url https://github.com/owner/repo/pull/42
```

### Optional Arguments
- `--output-json <path>`: Writes the final review state as a JSON file.

---

## Running Unit Tests

Unit tests are written using `pytest`. They use mocks to simulate subprocess executions (linters/compilers) and LLM tool invocations, allowing them to run offline in any environment.

Run the full test suite:
```bash
.venv\Scripts\python -m pytest tests/
```
