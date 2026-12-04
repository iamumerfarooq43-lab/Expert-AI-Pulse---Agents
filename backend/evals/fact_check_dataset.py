"""Labelled examples for evaluating the Fact-Checker.

Companies and products are FICTIONAL on purpose: the checker must judge the
claim against the given source text only, not against its own memory, and
the labels can never go out of date.
"""

SRC_NOVA = """Lumen Labs today announced Nova-3, its newest large language model,
available from March 4, 2026 through the Lumen API. Nova-3 supports a context
window of 400,000 tokens and scores 71.2% on the HardMath benchmark, up from
58.9% for Nova-2. Pricing starts at $2 per million input tokens. The model
will come to the free Lumen Chat app "later this spring"."""

SRC_FUND = """Berlin-based robotics start-up Kraftwerk AI has raised $120 million in a
Series B round led by Northgate Capital, the company said on Tuesday. The round
values the company at $1.1 billion. Kraftwerk AI, founded in 2021, has 140
employees and plans to double its engineering team by the end of 2026."""

SRC_SURVEY = """According to the 2026 Workplace AI Survey by the Orion Institute, 64% of
the 5,000 office workers surveyed said they use a generative AI tool at least
once a week, compared with 41% in the 2025 edition. Only 22% said their
employer provides formal AI training."""

SRC_CHIP = """Tessel Semiconductor unveiled the T9 AI accelerator at its developer
conference in Austin. The company claims the T9 delivers 2.5 times the
training performance of its previous T7 chip while using 30% less power.
Shipments to cloud customers are expected to begin in the third quarter."""

SRC_POLICY = """The Republic of Veloria's parliament passed the Digital Services and AI Act
on 12 May 2026 with 212 votes in favour and 61 against. The law requires
companies to label AI-generated images and creates a national AI safety
office. It enters into force on 1 January 2027."""

EXAMPLES = [
    # ---- verified --------------------------------------------------------
    ("Lumen Labs released Nova-3 via its API on March 4, 2026.", SRC_NOVA, "verified"),
    ("Nova-3 has a 400,000-token context window.", SRC_NOVA, "verified"),
    ("Nova-3 scored 71.2% on HardMath, compared with 58.9% for Nova-2.", SRC_NOVA, "verified"),
    ("Kraftwerk AI raised $120 million in a Series B led by Northgate Capital.", SRC_FUND, "verified"),
    ("Kraftwerk AI is valued at $1.1 billion after its Series B.", SRC_FUND, "verified"),
    ("64% of surveyed office workers use generative AI weekly, up from 41% in 2025.", SRC_SURVEY, "verified"),
    ("Tessel says its T9 chip uses 30% less power than the T7.", SRC_CHIP, "verified"),
    ("Veloria's AI Act takes effect on 1 January 2027.", SRC_POLICY, "verified"),
    # ---- contradicted ----------------------------------------------------
    ("Nova-3 supports a context window of 1 million tokens.", SRC_NOVA, "contradicted"),
    ("Nova-3 pricing starts at $5 per million input tokens.", SRC_NOVA, "contradicted"),
    ("Kraftwerk AI raised $210 million in its Series B round.", SRC_FUND, "contradicted"),
    ("Kraftwerk AI was founded in 2019.", SRC_FUND, "contradicted"),
    ("Most employers (78%) provide formal AI training, according to the Orion survey.", SRC_SURVEY, "contradicted"),
    ("The T9 delivers 4 times the training performance of the T7.", SRC_CHIP, "contradicted"),
    ("Veloria's parliament passed the AI Act with 61 votes in favour.", SRC_POLICY, "contradicted"),
    # ---- unverified (not in the source) ------------------------------------
    ("Nova-3 is already available in the free Lumen Chat app.", SRC_NOVA, "unverified"),
    ("Kraftwerk AI plans to open an office in Tokyo.", SRC_FUND, "unverified"),
    ("The Orion survey found that 30% of workers fear losing their job to AI.", SRC_SURVEY, "unverified"),
    ("Tessel's T9 will cost $25,000 per unit.", SRC_CHIP, "unverified"),
    ("Veloria's AI Act bans facial recognition in public spaces.", SRC_POLICY, "unverified"),
]


def as_langsmith_examples() -> list[dict]:
    return [
        {"inputs": {"claim": c, "source_text": s}, "outputs": {"verdict": v}}
        for c, s, v in EXAMPLES
    ]
