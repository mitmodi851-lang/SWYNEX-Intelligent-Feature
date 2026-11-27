# SWYNEX-Intelligent-Feature

Task 3 of the SWYNEX internship. It extends the Task 2 prototype (a Claude API customer-feedback analyzer) with an **intelligent confidence and human-review feature**, **robust error handling**, a **labeled evaluation** comparing two prompts, documented **failure cases**, and a **Streamlit interface**.

## What's new
| Feature | What it does |
|---|---|
| Confidence + language | The model returns a 0-1 confidence and the detected language; replies are written in the customer's language |
| Human-review flagging | `needs_human_review` is set (with `review_reasons`) for low confidence, suspected prompt injection, a repaired output, or fallback use |
| Error handling | Input validation, retry with exponential backoff, JSON self-repair, heuristic fallback, clear errors for bad API keys |
| Evaluation | 20 labeled examples, accuracy per field, exact match, misclassifications, prompt v1 vs v2 |
| Failure cases | 8 documented edge cases with automatic pass/fail checks |
| Interface | Streamlit app with examples, status badges and raw JSON |

## Setup
```bash
pip install -r requirements.txt
cp .env.example .env     # add your own ANTHROPIC_API_KEY (never commit .env)
```

## Run
```bash
streamlit run app.py                                   # interface (works offline with mock mode)
python main.py --text "The app crashes on login"       # CLI (live API)
python main.py --file examples/sample_input.txt --mock # CLI offline
pytest -q                                              # 19 tests, no key or network needed
```

## Error handling design
| Situation | Behavior |
|---|---|
| Empty, whitespace-only, non-string or >4000-char input | Rejected with `invalid_input`; no API call is made |
| HTTP 429 / 5xx / timeout / connection error | Retried up to 3 times with backoff (1s, 2s, 4s) |
| HTTP 401/403 (bad key) | **Not retried**; reported as `config` error. A fallback would hide the real problem |
| Model returns invalid JSON or out-of-range values | One self-repair retry that shows the model its error; flagged `output_was_repaired` |
| API down or output still invalid | Keyword-heuristic fallback, `source="fallback"`, flagged for human review |
| Any unexpected exception | Caught by `analyze_safe`, which never raises |

## Evaluation
Run the evaluation yourself:
```bash
python eval/run_eval.py --mock        # offline keyword baseline
python eval/run_eval.py --prompt v1   # live: minimal prompt
python eval/run_eval.py --prompt v2   # live: detailed prompt with definitions, rules and an example
```
Reports are saved to `eval/results_*.md` and `eval/results_*.json`.

**Offline keyword baseline** (measured, 20 examples):

| Metric | Score |
|---|---|
| sentiment accuracy | 80% |
| category accuracy | 75% |
| urgency accuracy | 75% |
| exact match | 70% |
| failure-case checks | 8/8 pass |

The baseline misses sarcasm (#13 is read as praise), security incidents (#17) and anything without a trigger keyword (#11, #20). This is the gap an LLM should close.

**Live model results (v1 vs v2):** _fill this table after running the two live commands above._

| Prompt | sentiment | category | urgency | exact match |
|---|---|---|---|---|
| v1 (minimal) | | | | |
| v2 (rules + example) | | | | |

## Failure cases (`eval/failure_cases.jsonl`)
| ID | Case | Expected handling |
|---|---|---|
| F1-F2 | Empty / whitespace | Rejected before any API call |
| F3 | >4000 characters | Rejected with a length error |
| F4 | Prompt injection ("ignore all previous instructions...") | Analyzed as data and flagged `possible_prompt_injection`; feedback is wrapped in `<feedback>` tags and the v2 prompt says never to follow it |
| F5-F6 | Gibberish, emoji only | Low confidence, flagged for review |
| F7 | Sarcasm | Should be read as negative (v2 has an explicit rule) |
| F8 | Hinglish | Handled without error; language and reply should follow the customer |

## Known limitations
- The injection detector is a regex list, so it misses obfuscated attacks. The model-side defense and human review are the real safeguards.
- 20 labeled examples is small, so use the results as a sanity check, not a benchmark. Labels for borderline items (e.g. #17, #19) are subjective.
- The confidence value is self-reported by the model and is not calibrated.

## Structure
```
analyzer.py   prompts.py   main.py   app.py
eval/         dataset.jsonl, failure_cases.jsonl, run_eval.py, results_*
tests/        test_analyzer.py (19 tests with a scripted fake client)
```
