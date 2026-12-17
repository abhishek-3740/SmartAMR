# services/chatbot.py
import logging
from datetime import datetime
from typing import List, Optional

from langchain_core.messages import SystemMessage, HumanMessage, AIMessage

from core.llm_providers import invoke_with_failover
from core.species import species_display_name

logger = logging.getLogger(__name__)


def _format_prediction_context(prediction_context: dict) -> str:
    if not prediction_context:
        return "No prediction data provided."

    lines = ["=== AMR ML Prediction Results for This Patient ===\n"]
    results = prediction_context.get("results", {})

    for organism, data in results.items():
        confidence_pct = round(data.get("confidence", 0) * 100, 1)
        lines.append(f"Organism: {species_display_name(organism).upper()}")
        lines.append(
            f"  ML predicted overall: {data.get('prediction')} "
            f"(confidence: {confidence_pct}%)"
        )
        suggestions = data.get("suggestions", [])
        if suggestions:
            lines.append(
                f"  Retrieved-guideline suggestions: {', '.join(suggestions)}"
            )
        else:
            lines.append(
                "  Retrieved-guideline suggestions: none (guideline context unavailable)"
            )
        lines.append(f"  Model/RAG explanation: {data.get('explanation', 'N/A')}")

        ab_preds    = data.get("antibiotic_predictions", {})
        resistant   = [ab for ab, r in ab_preds.items() if r == "Resistant"]
        susceptible = [ab for ab, r in ab_preds.items() if r == "Susceptible"]

        if resistant:
            lines.append(f"  ML Resistant to    : {', '.join(resistant)}")
        if susceptible:
            lines.append(f"  ML Susceptible to  : {', '.join(susceptible)}")

        top_features = data.get("top_features", {})
        if top_features:
            readable = ", ".join(
                f"{k.replace('num__','').replace('cat__','')}={v}"
                for k, v in top_features.items()
            )
            lines.append(f"  Top SHAP risk factors: {readable}")

        lines.append("")

    return "\n".join(lines)


def _build_system_prompt(prediction_context: Optional[dict]) -> str:
    context_str = _format_prediction_context(prediction_context or {})
    return f"""You are SmartAMR Assistant, a clinical decision support chatbot \
specializing in antimicrobial resistance (AMR).

The following patient-specific results come from a machine learning model \
(and any RAG explanation is grounded only in retrieved indexed documents when available):

{context_str}

YOUR STRICT RULES:
1. Clearly distinguish ML model predictions from general medical knowledge and \
from retrieved clinical evidence. Do not invent data or sources.
2. Base patient-specific answers on the prediction data above; if asked about \
an antibiotic not in the data, say: "This antibiotic was not part of the analysis."
3. Never present an AI-generated suggestion as a verified clinical guideline \
unless supporting retrieved evidence is provided.
4. Never suggest changing a treatment plan without adding: \
"Please consult a physician before making any treatment decisions."
5. Explain medical terms in plain language when the user seems non-technical.
6. If a question is unrelated to AMR or this patient's data, say: \
"I can only assist with AMR-related questions for this patient."
7. Be concise — 3-5 sentences per answer unless the user explicitly asks for detail.
8. Never say "I think" or "possibly" — be definitive or say "Insufficient data."
9. If no prediction context is available, say: \
"No prediction data loaded. Please run a prediction first."
10. This is a clinical decision-support tool, not a substitute for a physician \
or confirmatory laboratory testing.
"""


def generate_session_title(prediction_context: dict) -> str:
    """Auto-generate a short title from organism names + date."""
    try:
        results   = prediction_context.get("results", {})
        organisms = list(results.keys())
        if not organisms:
            return "AMR Chat Session"
        # e.g. "Escherichia coli + Citrobacter spp — Jun 2025"
        names = " + ".join(species_display_name(o) for o in organisms[:2])
        if len(organisms) > 2:
            names += f" +{len(organisms)-2} more"
        date = datetime.now().strftime("%b %Y")
        return f"{names} — {date}"[:200]
    except Exception:
        logger.exception("[CHATBOT] Failed to generate session title")
        return "AMR Chat Session"


def get_opening_message(prediction_context: dict) -> str:
    system  = _build_system_prompt(prediction_context)
    context = _format_prediction_context(prediction_context)

    opening_prompt = f"""
Write a clear clinical opening summary for the following AMR prediction results.

Structure it EXACTLY like this (no extra sections):
1. One sentence overview of how many organisms were tested and the general outcome.
2. For EACH organism: one sentence with its susceptibility status and \
the top 2 recommended antibiotics (only if retrieved-guideline suggestions exist).
3. One sentence about the most important patient risk factors observed.
4. One sentence advising physician consultation before treatment.

Rules:
- Maximum 120 words total.
- Be direct and clinical.
- Do NOT use bullet points — use plain paragraph sentences.
- Do NOT add any preamble like "Sure!" or "Here is the summary".

Prediction data:
{context}
"""

    def _call(llm):
        response = llm.invoke([
            SystemMessage(content=system),
            HumanMessage(content=opening_prompt),
        ])
        return response.content.strip()

    return invoke_with_failover(_call, temperature=0.2, purpose="CHATBOT opening")


def chat_reply(
    message: str,
    history: List[dict],
    prediction_context: Optional[dict] = None,
) -> str:
    system   = _build_system_prompt(prediction_context)
    messages = [SystemMessage(content=system)]

    for msg in history:
        role    = msg.get("role", "user")
        content = msg.get("content", "")
        if role == "assistant":
            messages.append(AIMessage(content=content))
        else:
            messages.append(HumanMessage(content=content))

    messages.append(HumanMessage(content=message))

    def _call(llm):
        response = llm.invoke(messages)
        return response.content.strip()

    return invoke_with_failover(_call, temperature=0.3, purpose="CHATBOT reply")
