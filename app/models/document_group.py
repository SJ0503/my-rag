"""기존 MySQL document_groups / document_group_items 테이블과 대응하는 ORM."""
from datetime import datetime
from sqlalchemy import BigInteger, DateTime, ForeignKey, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base


class DocumentGroup(Base):
    __tablename__ = "document_groups"

    doc_group_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.user_id"), nullable=False)
    group_name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP"))


class DocumentGroupItem(Base):
    __tablename__ = "document_group_items"

    doc_group_item_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    doc_group_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("document_groups.doc_group_id", ondelete="CASCADE"), nullable=False)
    document_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("documents.document_id", ondelete="CASCADE"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP"))
