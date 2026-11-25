"""What one LLM call costs, from the provider's published list price.

Prices are USD per 1M tokens, standard (paid) tier, text input. Output includes thinking
tokens. Source: https://ai.google.dev/gemini-api/docs/pricing, read 2026-11-25. Change a price
here and in docs/tech/model-prompt-registry.md together. A model not listed costs `None`
(unknown), never 0.
"""

PRICES_PER_MTOK: dict[str, tuple[float, float]] = {
    # model: (input, output)
    "gemini-3.1-flash-lite": (0.25, 1.50),
}


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float | None:
    price = PRICES_PER_MTOK.get(model)
    if price is None:
        return None
    return round((input_tokens * price[0] + output_tokens * price[1]) / 1_000_000, 8)
