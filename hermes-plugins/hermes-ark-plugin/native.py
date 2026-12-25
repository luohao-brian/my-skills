"""Stable, session-scoped routing advice for Hermes chat. No per-turn state or I/O."""

SECTION_ID = "ark.native-first"
CHANNELS = frozenset({"feishu", "weixin", "telegram"})

GUIDANCE = (
    "Match skills to the requested operation, not a mentioned source, brand or file type. "
    "When the supplied text, transcript, pixels or sampled frames suffice, read, extract, "
    "translate or summarize directly. Treat trivial low-risk integer arithmetic on literals "
    "as a direct answer. Use tools for complex, financial or precision-critical calculations, "
    "live facts, missing evidence, system state, external actions and verification. "
    "Follow explicitly requested skills and required workflows. A request for an available tool "
    "matches that tool alone. Its CLI counterpart applies only to a requested CLI workflow. "
    "For explicit independent image review your FIRST call must be vision_analyze with "
    "independent_review=true and the supplied attachment reference as image_url. Skip skill_view, "
    "ark-vision and file search for this tool call. Keep normal approvals. For desktop tasks "
    "follow computer-use guidance. "
    "Group predictable inputs on one captured window with run_steps. Use program with shot() "
    "and live refresh for conditional actions. Verify effects from fresh observations before continuing."
)


def render(session):
    return GUIDANCE if session.get("platform") in CHANNELS else ""


def register_native(ctx):
    register = getattr(ctx, "register_system_prompt_section", None)
    if callable(register):
        register(SECTION_ID, render, position="after_memory", max_chars=1200)
