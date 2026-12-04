
"""
Lenary 문서 처리 서비스.

업로드된 PDF에서 텍스트를 추출하고,
청크로 분할하여 MySQL document_chunks에 저장한다.

기존 파일 업로드 기능과 독립적으로 동작한다.
"""

import logging
import re
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.document import Document
from app.models.document_chunk import DocumentChunk

from app.services.document_extractor import extract_pdf_text
from app.services.chunking_service import create_chunks


logger = logging.getLogger(__name__)

# FastAPI 프로젝트 루트
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# 실제 업로드 파일 저장 폴더
UPLOAD_DIR = (PROJECT_ROOT / "uploads").resolve()

# 업로드 API에서 사용하는 UUID 파일명 규칙
STORAGE_NAME_PATTERN = re.compile(
    r"[a-f0-9]{32}\.pdf",
    re.IGNORECASE
)


def get_safe_pdf_path(
    document: Document,
    user_id: int
) -> Path:
    """
    DB에 저장된 상대 경로를 검증하고,
    실제 PDF 파일의 절대 경로를 반환한다.
    """

    # PDF만 우선 지원
    if document.file_type.lower().lstrip(".") != "pdf":
        raise HTTPException(
            status_code=415,
            detail="현재 문서 처리는 PDF만 지원합니다."
        )

    relative_path = Path(document.file_path)

    # 업로드 API의 파일 저장 구조:
    # uploads/{user_id}/{uuid}.pdf
    expected_parts = (
        "uploads",
        str(user_id)
    )

    valid_path = (
        not relative_path.is_absolute()
        and len(relative_path.parts) == 3
        and relative_path.parts[:2] == expected_parts
        and STORAGE_NAME_PATTERN.fullmatch(
            relative_path.name
        ) is not None
    )

    if not valid_path:
        raise HTTPException(
            status_code=400,
            detail="문서의 저장 경로가 올바르지 않습니다."
        )

    # UUID 파일명과 사용자별 디렉터리로 경로 구성
    file_path = (
        UPLOAD_DIR
        / str(user_id)
        / relative_path.name
    ).resolve()

    # 심볼릭 링크 등을 통한 외부 경로 접근 방지
    allowed_dir = (
        UPLOAD_DIR / str(user_id)
    ).resolve()

    if file_path.parent != allowed_dir:
        raise HTTPException(
            status_code=400,
            detail="허용되지 않은 문서 경로입니다."
        )

    if not file_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="서버에 원본 PDF 파일이 없습니다."
        )

    return file_path


def process_document(
    db: Session,
    document_id: int,
    user_id: int
) -> dict:
    """
    문서 한 개를 PDF 추출 및 청킹 처리한다.

    처리 흐름:
        1. 문서 조회 및 소유권 확인
        2. 처리 상태를 processing으로 변경
        3. PDF 텍스트 추출
        4. 텍스트 청킹
        5. MySQL에 청크 저장
        6. 처리 상태를 completed로 변경

    동일 문서의 중복 처리도 방지한다.
    """

    # 1. 문서 행을 잠그고 조회
    # 동시에 같은 문서를 처리하는 요청을 방지한다.
    document = db.scalar(
        select(Document)
        .where(
            Document.document_id == document_id,
            Document.user_id == user_id,
            Document.processing_status != "deleted"
        )
        .with_for_update()
    )

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="문서를 찾을 수 없습니다."
        )

    # 2. 이미 진행 중인 문서인지 확인
    if document.processing_status == "processing":
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="이미 처리 중인 문서입니다."
        )

    # 이미 완료된 문서는 다시 처리하지 않는다.
    # 추후 재처리 기능을 별도로 구현할 예정.
    if document.processing_status == "completed":
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="이미 처리가 완료된 문서입니다."
        )

    # 3. 파일 경로 및 존재 여부 검증
    try:
        file_path = get_safe_pdf_path(
            document,
            user_id
        )
    except HTTPException:
        db.rollback()
        raise

    # 4. DB 처리 상태 변경
    document.processing_status = "processing"
    document.processing_error = None

    try:
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("문서 처리 상태 변경 실패")
        raise HTTPException(
            status_code=500,
            detail="문서 처리 시작에 실패했습니다."
        )

    try:
        # 5. PDF 텍스트 추출
        pages = extract_pdf_text(file_path)

        # 6. 추출된 텍스트 청킹
        chunks = create_chunks(
            pages=pages,
            chunk_size=800,
            overlap=120
        )

        if not chunks:
            raise ValueError(
                "문서에서 생성된 청크가 없습니다."
            )

        # 7. 기존 청크 제거
        # 실패 후 재시도하는 경우의 중복 저장 방지
        # 아직 embeddings를 구현하지 않은 단계에서 사용.
        db.execute(
            delete(DocumentChunk).where(
                DocumentChunk.document_id == document_id
            )
        )

        # 8. 새 청크 ORM 객체 생성
        chunk_objects = []

        for chunk in chunks:
            chunk_objects.append(
                DocumentChunk(
                    document_id=document_id,
                    chunk_index=chunk["chunk_index"],
                    content=chunk["content"],
                    page_number=chunk["page_number"],
                    slide_number=None,
                    section_title=chunk.get("section_title"),
                    token_count=chunk.get("token_count")
                )
            )

        # 9. DB 세션에 청크 추가
        db.add_all(chunk_objects)

        # INSERT 실행
        db.flush()

        # 10. 완료 상태 변경
        document.processing_status = "completed"
        document.processing_error = None

        # 청크 저장과 완료 상태 변경을
        # 하나의 트랜잭션으로 확정
        db.commit()

        return {
            "document_id": document_id,
            "status": "completed",
            "page_count": len(pages),
            "chunk_count": len(chunks)
        }

    except Exception as exc:
        # 저장 도중 실패했다면 해당 작업 롤백
        db.rollback()

        logger.exception(
            "문서 처리 실패: document_id=%s",
            document_id
        )

        # 실패 상태를 별도로 기록
        try:
            failed_document = db.get(
                Document,
                document_id
            )

            if failed_document is not None:
                failed_document.processing_status = "failed"
                failed_document.processing_error = str(exc)[:2000]
                db.commit()

        except Exception:
            db.rollback()
            logger.exception("문서 실패 상태 기록 실패")

        raise HTTPException(
            status_code=500,
            detail="문서 처리 중 오류가 발생했습니다."
        ) from exc
