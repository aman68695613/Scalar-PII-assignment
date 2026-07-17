"""
spaCy NLP engine + Presidio AnalyzerEngine configuration.

Loads en_core_web_md (not lg — Vercel's 500MB limit; md shares the
same NER architecture, accuracy loss is minimal for formal/clean docs)
and registers all custom recognizers alongside Presidio's built-in ones.
"""

from presidio_analyzer import AnalyzerEngine
from presidio_analyzer.nlp_engine import SpacyNlpEngine, NlpEngineProvider

from pii.recognizers import ALL_CUSTOM_RECOGNIZERS


def _build_nlp_engine() -> SpacyNlpEngine:
    """Create a SpacyNlpEngine configured with en_core_web_md."""
    configuration = {
        "nlp_engine_name": "spacy",
        "models": [{"lang_code": "en", "model_name": "en_core_web_md"}],
    }
    provider = NlpEngineProvider(nlp_configuration=configuration)
    return provider.create_engine()


def build_analyzer() -> AnalyzerEngine:
    """
    Build a fully-configured Presidio AnalyzerEngine with:
    - spaCy en_core_web_md NLP engine for PERSON, ORG, GPE, LOC entities
    - All custom PatternRecognizers from recognizers.py
    - Presidio's built-in recognizers (where they don't conflict)

    Returns a ready-to-use AnalyzerEngine instance.
    """
    nlp_engine = _build_nlp_engine()

    analyzer = AnalyzerEngine(
        nlp_engine=nlp_engine,
        supported_languages=["en"],
    )

    # Register all custom recognizers
    for recognizer_cls in ALL_CUSTOM_RECOGNIZERS:
        analyzer.registry.add_recognizer(recognizer_cls())

    return analyzer


from typing import Optional

# Module-level singleton — initialized once, reused across requests
_analyzer: Optional[AnalyzerEngine] = None


def get_analyzer() -> AnalyzerEngine:
    """Get or create the singleton AnalyzerEngine."""
    global _analyzer
    if _analyzer is None:
        _analyzer = build_analyzer()
    return _analyzer
