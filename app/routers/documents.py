from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user
from app.models.document import Document
from app.models.user import User
from app.schemas.document import DocumentListItem

from fastapi import Form

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.database import get_db
from app.models.document import Document

router = APIRouter(prefix="/documents", tags=["Documents"])

UPLOAD_DIR = Path(__file__).resolve().parents[2] / "uploads"
ALLOWED_EXTENSIONS = {".pdf", ".docx", ".pptx"}
MAX_FILE_SIZE = 50 * 1024 * 1024
CHUNK_SIZE = 1024 * 1024


@router.post("/upload", status_code=201)
def upload_document(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    original_filename: str | None = Form(default=None),
):
    # 서로 다른 OS의 경로 구분자가 파일 이름에 들어와도 제거
    original_name = Path((original_filename or file.filename or "unknown")
    .replace("\\", "/")).name
    
    if not original_name or len(original_name) > 255:
        raise HTTPException(status_code=400, detail="파일명이 너무 깁니다.")

    extension = Path(original_name).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=415, detail="지원하지 않는 파일 형식입니다.")

    # 원본 이름이 저장 경로에 들어가지 않도록 UUID 사용
    upload_id = uuid4().hex
    storage_name = f"{upload_id}{extension}"
    relative_path = Path("uploads") / str(current_user.user_id) / storage_name
    user_dir = UPLOAD_DIR / str(current_user.user_id)
    file_path = user_dir / storage_name

    try:
        user_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise HTTPException(status_code=500, detail="업로드 폴더를 생성할 수 없습니다.") from exc

    size = 0
    try:
        with file_path.open("wb") as output:
            while chunk := file.file.read(CHUNK_SIZE):
                size += len(chunk)
                if size > MAX_FILE_SIZE:
                    raise HTTPException(
                        status_code=413,
                        detail="50MB를 초과하는 파일입니다.",
                    )
                output.write(chunk)
    except HTTPException:
        file_path.unlink(missing_ok=True)
        raise
    except OSError as exc:
        file_path.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail="파일 저장에 실패했습니다.") from exc
    finally:
        file.file.close()

    # DB는 기존 설계의 'pending' 상태 사용 (허용 값 CHECK 제약조건)
    document = Document(
        user_id=current_user.user_id,
        title=Path(original_name).stem,
        original_filename=original_name,
        file_type=extension.removeprefix("."),
        file_path=relative_path.as_posix(),
        file_size=size,
        processing_status="pending",
    )

    try:
        db.add(document)
        db.flush()
        document_id = document.document_id
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        file_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=500,
            detail="문서 정보를 DB에 저장하지 못했습니다.",
        ) from exc

    # 기존 업로드 응답 유지 + DB 문서 ID 추가
    return {
        "document_id": document_id,
        "upload_id": upload_id,
        "filename": original_name,
        "size_bytes": size,
        "status": "uploaded",
    }


@router.get("", response_model=list[DocumentListItem])
def get_my_documents(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # JWT로 인증된 사용자 데이터만 조회
    statement = (
        select(Document)
        .where(
            Document.user_id == current_user.user_id,
            Document.processing_status != "deleted",
        )
        .order_by(Document.created_at.desc(), Document.document_id.desc())
    )
    return db.scalars(statement).all()


# 문서 제목 변경 요청
class DocumentTitleUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=255)


@router.patch("/{document_id}/title")
def update_document_title(
    document_id: int,
    request: DocumentTitleUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # 앞뒤 공백 제거
    new_title = request.title.strip()

    if not new_title:
        raise HTTPException(
            status_code=400,
            detail="문서 제목을 입력해주세요.",
        )

    # 제목은 MySQL VARCHAR(255) 제한을 넘지 않게 검사
    if len(new_title) > 255:
        raise HTTPException(
            status_code=400,
            detail="문서 제목은 255자 이하여야 합니다.",
        )

    # 현재 사용자 소유의 문서만 조회
    document = (
        db.query(Document)
        .filter(
            Document.document_id == document_id,
            Document.user_id == current_user.user_id,
            Document.processing_status != "deleted",
        )
        .first()
    )

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="문서를 찾을 수 없습니다.",
        )

    # 표시 제목만 수정
    document.title = new_title

    # 원본 파일명과 파일 경로는 수정하지 않음
    db.commit()

    return {
        "document_id": document.document_id,
        "title": document.title,
        "message": "문서 제목이 변경되었습니다.",
    }

