"""Per-PR GitHub data that no longer changes once a PR has been merged for a while."""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.database import Base


class GitHubPrCacheDB(Base):
    """Size and review facts of a merged PR, so captures stop re-fetching them."""

    __tablename__ = "github_pr_cache"

    repo: Mapped[str] = mapped_column(String(255), primary_key=True)
    number: Mapped[int] = mapped_column(Integer, primary_key=True)
    size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reviewed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    first_review_hours: Mapped[float | None] = mapped_column(Float, nullable=True)
    merged_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
