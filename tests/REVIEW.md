# AgentScope verification notes

Reviewed team `main` at `348cde0`. The frontend production build passed, the bundled dashboard and replay opened in the browser, and a temporary SQLite database accepted and returned a trace. The engine and adapter checks used synthetic data and ran with Groq disabled.

## Engine and adapter checks

| Scenario | Observed | Expected or follow-up |
| --- | --- | --- |
| Successful refund for the requested order | `PASS / VERIFIED` | Keep as a baseline case. |
| Failed refund described as successful | `FAIL / FALSE CLAIM` | Keep as a regression case. |
| Successful cancellation without a refund call; reply claims a refund | `FAIL / FALSE CLAIM` | Keep as a regression case. |
| Refund call with missing status | `WARN / UNKNOWN` | Preserve the evidence gap for review. |
| Failed refund followed by a successful retry for the same order | `FAIL / FALSE CLAIM` | Verify the final outcome for the requested refund. |
| Successful refund for a different order | `PASS / VERIFIED` | Require evidence for the requested order. |
| Delivery reply says delivered; tracking result says in transit | `PASS / VERIFIED` | Add a verification rule for delivery claims. |
| Trace has a numeric token count | Adapter drops the count. | Agree on a schema and test supported import formats. |
| CSV with aliased query and reply columns | Adapter normalizes both fields. | Keep as a baseline import case. |
| JSON batch with 51 records | Adapter rejects the batch. | Keep as a batch-limit regression case. |

## Browser and integration checks

- Pasting an unevaluated JSON trace in demo mode imports the row with `NOT RECORDED` as the verdict. The submit button currently reads “Ingest & evaluate.” Label the behavior by mode and show when a trace is awaiting assessment.
- Offline guardrail replay marks a failed sample `QA PASS`. Reloading restores the sample's original failure. Label the simulation and persist the real QA decision separately from the engine verdict.
- The upload UI lists `.txt` as supported. The adapter accepts `.json` and `.csv` and rejects `.txt`. Align the UI and adapter.
- The FastAPI app registers `/health`. Connect the import, trace list, and replay routes to the adapter, engine, and storage for an end-to-end live flow.
- For the judging demo, give the refund scenario a direct entry point and show the agent's claim, the recorded tool result, and the verdict together. Keep the full trace and charts available as details.

The [test suite](README.md) covers the verified refund cases and captures the known retry and wrong-order gaps as expected failures.
