
"""
Lenary 문서 청크 ORM 모델.

MySQL document_chunks 테이블에 대응한다.

문서 하나는 여러 청크를 가질 수 있으며,
청크는 원본 문서의 페이지 및 순서 정보를 보존한다.
"""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class DocumentChunk(Base):
    """document_chunks 테이블 ORM 모델."""

    __tablename__ = "document_chunks"

    # 실제 MySQL 테이블에 존재하는 제약조건
    __table_args__ = (
        UniqueConstraint(
            "document_id",
            "chunk_index",
            name="uq_document_chunk_index"
        ),
        CheckConstraint(
            "chunk_index >= 0",
            name="chk_document_chunks_index"
        ),
        CheckConstraint(
            "page_number IS NULL OR page_number > 0",
            name="chk_document_chunks_page"
        ),
        CheckConstraint(
            "slide_number IS NULL OR slide_number > 0",
            name="chk_document_chunks_slide"
        ),
        CheckConstraint(
            "token_count IS NULL OR token_count >= 0",
            name="chk_document_chunks_token_count"
        ),
    )

    # 청크 고유 ID
    chunk_id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=True
    )

    # 청크가 속한 문서 ID
    document_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey(
            "documents.document_id",
            ondelete="CASCADE",
            onupdate="CASCADE"
        ),
        nullable=False
    )

    # 문서 내부 청크 순서 (0부터 시작)
    chunk_index: Mapped[int] = mapped_column(
        Integer,
        nullable=False
    )

    # 청크에 저장될 텍스트
    content: Mapped[str] = mapped_column(
        Text,
        nullable=False
    )

    # PDF 페이지 번호
    page_number: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True
    )

    # PPT 슬라이드 번호
    slide_number: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True
    )

    # 원본 문서의 섹션 제목
    section_title: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True
    )

    # 실제 토큰 개수 (추후 계산)
    token_count: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True
    )

    # 청크 생성 일시
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP")
    )
