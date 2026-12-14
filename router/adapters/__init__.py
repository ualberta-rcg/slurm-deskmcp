"""Provider adapters, kept separate by wire shape.

`openai_compat` handles Aleph `/v1` and any generic OpenAI-compatible endpoint;
`anthropic_compat` handles `/anthropic`-style messages. Never mix the two.
Both return an OpenAI-shaped normalized body so agent/loop.py stays simple.
"""
from . import anthropic_compat, openai_compat  # noqa: F401

ADAPTERS = {"openai_compat": openai_compat, "anthropic_compat": anthropic_compat}
