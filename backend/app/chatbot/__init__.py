"""The AML Reviewer Copilot's tools: read-only, deterministic, one `{status, data, meta}` each.

**Owner:** M3 (chatbot "Người 1": tools and audit). The LLM layer (`ekyc.agent`) never imports
this package: the API route injects the tools as callables (S-13).
"""
