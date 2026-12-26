"""YourVoiceOS: audio token prices for Gemini Live models (fork, add-only).

Gemini Live (speech to speech) is billed by tokens, with audio tokens far
dearer than text ones, and Dograh records its usage as LLM tokens with the
audio part split out (input_audio_tokens, output_audio_tokens). This adds
two nullable audio price columns to the yvos rate card and seeds the Live
models with the prices on Google's pricing page on 18 Dec 2026, at Rs 90
per dollar. No Dograh table is touched.

Revision ID: c3e9a7f4b1d8
Revises: f8c3a1d6e2b9
Create Date: 2026-12-18
"""

import sqlalchemy as sa
from alembic import op

revision = "c3e9a7f4b1d8"
down_revision = "f8c3a1d6e2b9"
branch_labels = None
depends_on = None

# match, label, text in, text out, audio in, audio out (paise per 1M tokens)
LIVE_RATES = [
    ("gemini38live", "Gemini 3.8 Live", 6750, 40500, 27000, 108000),
    ("gemini4live", "Gemini 4 Live", 6750, 40500, 27000, 108000),
    ("geminilive1", "Gemini Live 1", 6750, 40500, 27000, 108000),
    ("gemini31flashlive", "Gemini 3.1 Flash Live", 6750, 40500, 27000, 108000),
    (
        "gemini25flashnativeaudio",
        "Gemini 2.5 Flash native audio",
        4500,
        18000,
        27000,
        108000,
    ),
]


def upgrade() -> None:
    op.add_column(
        "yvos_provider_rates",
        sa.Column("price_audio_in_paise", sa.Numeric(14, 4), nullable=True),
    )
    op.add_column(
        "yvos_provider_rates",
        sa.Column("price_audio_out_paise", sa.Numeric(14, 4), nullable=True),
    )
    insert = sa.text(
        "INSERT INTO yvos_provider_rates (kind, match, label, price_in_paise, "
        "price_out_paise, price_audio_in_paise, price_audio_out_paise, is_active) "
        "VALUES ('llm', :match, :label, :tin, :tout, :ain, :aout, true) "
        "ON CONFLICT ON CONSTRAINT uq_yvos_rate_kind_match DO NOTHING"
    )
    for match, label, tin, tout, ain, aout in LIVE_RATES:
        op.execute(
            insert.bindparams(
                match=match, label=label, tin=tin, tout=tout, ain=ain, aout=aout
            )
        )


def downgrade() -> None:
    op.execute(
        sa.text(
            "DELETE FROM yvos_provider_rates WHERE kind = 'llm' AND match IN :m"
        ).bindparams(
            sa.bindparam("m", expanding=True, value=[r[0] for r in LIVE_RATES])
        )
    )
    op.drop_column("yvos_provider_rates", "price_audio_out_paise")
    op.drop_column("yvos_provider_rates", "price_audio_in_paise")
