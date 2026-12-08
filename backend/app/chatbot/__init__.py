"""The AML Reviewer Assistant's tools: read-only, deterministic, one `{status, data, meta}` each.

**Owner:** M3 (the tools and the turn record). The LLM layer (`ekyc.agent`) never imports
this package: the API route injects the tools as callables (S-13).
"""
