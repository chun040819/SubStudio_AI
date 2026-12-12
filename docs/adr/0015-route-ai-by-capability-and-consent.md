# Route AI requests by capability and Project consent

Prefer school iAI through replaceable providers, with Nkust handling selected frames before dedicated OCR and a separate provider for optional forced alignment. Require consent per Project, provider and data type so retries or capability gaps cannot silently expand disclosure. Native tool calls and structured JSON requests share one validated execution path because gateway capabilities can differ from model capabilities.

## Consequences

Bound retries and degrade only the affected feature. A provider switch requires authorization, and a failed tool call must never be replayed through another interface as a new edit.
