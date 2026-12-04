"""사용자 문서 업로드/목록/제목 변경/그룹 관리 API.

기존 API 기능을 보존하면서 그룹 관련 기능을 추가했다.
사용자 식별은 항상 JWT 의존성(get_current_user)에서 획득한다.
"""
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user
from app.models.document import Document
from app.models.document_group import DocumentGroup, DocumentGroupItem
from app.models.user import User
from app.schemas.document import (
    DocumentGroupAssignment,
    DocumentGroupResponse,
    DocumentListItem,
    GroupNameRequest,
)

import logging, re

from app.services.document_service import process_document

from pydantic import BaseModel, Field
from sqlalchemy import select, delete
from sqlalchemy.exc import SQLAlchemyError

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
    # iOS 캐시 파일명이 UUID여도 별도 전송된 원본 파일명을 사용한다.
    original_name = Path(
        (original_filename or file.filename or "unknown").replace("\\", "/")
    ).name
    if not original_name or len(original_name) > 255:
        raise HTTPException(status_code=400, detail="파일명이 없거나 너무 깁니다.")

    extension = Path(original_name).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=415, detail="지원하지 않는 파일 형식입니다.")

    # UUID는 파일 저장용 이름이며, 앱에 표시하는 제목과 구분한다.
    upload_id = uuid4().hex
    storage_name = f"{upload_id}{extension}"
    relative_path = Path("uploads") / str(current_user.user_id) / storage_name
    user_dir = UPLOAD_DIR / str(current_user.user_id)
    file_path = user_dir / storage_name
    try:
        user_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise HTTPException(status_code=500, detail="업로드 폴더 생성 실패") from exc

    size = 0
    try:
        with file_path.open("wb") as output:
            while chunk := file.file.read(CHUNK_SIZE):
                size += len(chunk)
                if size > MAX_FILE_SIZE:
                    raise HTTPException(status_code=413, detail="50MB를 초과하는 파일입니다.")
                output.write(chunk)
    except HTTPException:
        file_path.unlink(missing_ok=True)
        raise
    except OSError as exc:
        file_path.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail="파일 저장 실패") from exc
    finally:
        file.file.close()

    # 기존 documents 테이블에 메타데이터를 저장한다.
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
        raise HTTPException(status_code=500, detail="문서 DB 저장 실패") from exc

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
    # 로그인한 사용자의 삭제되지 않은 문서만 조회한다.
    docs = db.scalars(
        select(Document)
        .where(
            Document.user_id == current_user.user_id,
            Document.processing_status != "deleted",
        )
        .order_by(Document.created_at.desc(), Document.document_id.desc())
    ).all()

    # 문서-그룹 연결 정보를 별도 조회해 각 문서 응답에 포함한다.
    memberships = db.execute(
        select(DocumentGroupItem.document_id, DocumentGroupItem.doc_group_id)
        .join(Document, Document.document_id == DocumentGroupItem.document_id)
        .join(DocumentGroup, DocumentGroup.doc_group_id == DocumentGroupItem.doc_group_id)
        .where(
            Document.user_id == current_user.user_id,
            DocumentGroup.user_id == current_user.user_id,
        )
    ).all()
    group_map: dict[int, list[int]] = {}
    for doc_id, group_id in memberships:
        group_map.setdefault(doc_id, []).append(group_id)

    return [
        DocumentListItem.model_validate(doc).model_copy(
            update={"group_ids": group_map.get(doc.document_id, [])}
        )
        for doc in docs
    ]


# 그룹 경로는 문서 ID를 받는 경로보다 앞에 선언한다.
@router.get("/groups", response_model=list[DocumentGroupResponse])
def list_document_groups(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return db.scalars(
        select(DocumentGroup)
        .where(DocumentGroup.user_id == current_user.user_id)
        .order_by(DocumentGroup.created_at.asc(), DocumentGroup.doc_group_id.asc())
    ).all()


@router.post("/groups", response_model=DocumentGroupResponse, status_code=201)
def create_document_group(
    request: GroupNameRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    name = request.group_name.strip()
    if not name:
        raise HTTPException(400, "그룹 이름을 입력해주세요.")
    existing = db.scalar(
        select(DocumentGroup.doc_group_id).where(
            DocumentGroup.user_id == current_user.user_id,
            func.lower(DocumentGroup.group_name) == name.lower(),
        )
    )
    if existing is not None:
        raise HTTPException(409, "동일한 이름의 그룹이 있습니다.")
    group = DocumentGroup(user_id=current_user.user_id, group_name=name)
    try:
        db.add(group)
        db.commit()
        db.refresh(group)
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(500, "그룹 저장 실패") from exc
    return group


@router.patch("/groups/{group_id}", response_model=DocumentGroupResponse)
def rename_document_group(
    group_id: int,
    request: GroupNameRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    group = db.scalar(select(DocumentGroup).where(
        DocumentGroup.doc_group_id == group_id,
        DocumentGroup.user_id == current_user.user_id,
    ))
    if not group:
        raise HTTPException(404, "그룹을 찾지 못했습니다.")
    name = request.group_name.strip()
    if not name:
        raise HTTPException(400, "그룹 이름을 입력해주세요.")
    duplicate = db.scalar(select(DocumentGroup.doc_group_id).where(
        DocumentGroup.user_id == current_user.user_id,
        DocumentGroup.doc_group_id != group_id,
        func.lower(DocumentGroup.group_name) == name.lower(),
    ))
    if duplicate is not None:
        raise HTTPException(409, "동일한 이름의 그룹이 있습니다.")
    group.group_name = name
    try:
        db.commit()
        db.refresh(group)
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(500, "그룹 이름 변경 실패") from exc
    return group


@router.delete("/groups/{group_id}", status_code=204)
def delete_document_group(
    group_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    group = db.scalar(select(DocumentGroup).where(
        DocumentGroup.doc_group_id == group_id,
        DocumentGroup.user_id == current_user.user_id,
    ))
    if group is None:
        raise HTTPException(404, "그룹을 찾지 못했습니다.")
    try:
        # 소속 관계만 제거한다. 실제 documents와 원본 파일은 삭제하지 않는다.
        db.execute(delete(DocumentGroupItem).where(DocumentGroupItem.doc_group_id == group_id))
        db.delete(group)
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(500, "그룹 삭제 실패") from exc


@router.put("/{document_id}/group")
def assign_document_group(
    document_id: int,
    request: DocumentGroupAssignment,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    document = db.scalar(select(Document).where(
        Document.document_id == document_id,
        Document.user_id == current_user.user_id,
        Document.processing_status != "deleted",
    ))
    if document is None:
        raise HTTPException(404, "문서를 찾지 못했습니다.")

    if request.group_id is not None:
        group = db.scalar(select(DocumentGroup).where(
            DocumentGroup.doc_group_id == request.group_id,
            DocumentGroup.user_id == current_user.user_id,
        ))
        if group is None:
            raise HTTPException(404, "그룹을 찾지 못했습니다.")

    try:
        # 현 UI는 문서당 그룹 1개만 선택하므로 기존 연결을 교체한다.
        db.execute(delete(DocumentGroupItem).where(
            DocumentGroupItem.document_id == document_id
        ))
        if request.group_id is not None:
            db.add(DocumentGroupItem(document_id=document_id, doc_group_id=request.group_id))
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(500, "문서 그룹 지정 실패") from exc
    return {"document_id": document_id, "group_id": request.group_id}


# 기존 제목 변경 기능 유지 (그룹 지정 메뉴와 공존).
class DocumentTitleUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=255)


@router.patch("/{document_id}/title")
def update_document_title(
    document_id: int,
    request: DocumentTitleUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    new_title = request.title.strip()
    if not new_title:
        raise HTTPException(400, "문서 제목을 입력해주세요.")
    document = db.scalar(select(Document).where(
        Document.document_id == document_id,
        Document.user_id == current_user.user_id,
        Document.processing_status != "deleted",
    ))
    if document is None:
        raise HTTPException(404, "문서를 찾지 못했습니다.")
    document.title = new_title
    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(500, "문서 제목 변경 실패") from exc
    return {"document_id": document_id, "title": new_title, "message": "문서 제목이 변경되었습니다."}

@router.delete("/{document_id}", status_code=204)
def delete_my_document(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """소유 문서의 DB 레코드를 삭제하고 업로드 원본 파일도 정리한다."""
    document = db.scalar(select(Document).where(
        Document.document_id == document_id,
        Document.user_id == current_user.user_id,
        Document.processing_status != "deleted",
    ))
    if document is None:
        raise HTTPException(status_code=404, detail="문서를 찾지 못했습니다.")

    # 직접 업로드한 UUID 파일 경로인지 확인하여 임의 경로 삭제를 방지한다.
    relative_path = Path(document.file_path)
    expected_parent = ("uploads", str(current_user.user_id))
    pattern = r"[a-f0-9]{32}\.(pdf|docx|pptx)"
    safe_file = (
        relative_path.parts[:2] == expected_parent
        and len(relative_path.parts) == 3
        and re.fullmatch(pattern, relative_path.name, flags=re.IGNORECASE) is not None
    )
    file_path = UPLOAD_DIR / str(current_user.user_id) / relative_path.name if safe_file else None

    try:
        # DB 외래키 ON DELETE CASCADE가 문서-그룹 연결과 하위 RAG 기록을 정리한다.
        db.delete(document)
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail="문서 삭제에 실패했습니다.") from exc

    # DB 삭제 후 파일 삭제: 실패하더라도 DB 삭제 결과를 되돌릴 수 없으므로 기록한다.
    if file_path is not None:
        try:
            file_path.unlink(missing_ok=True)
        except OSError:
            logging.getLogger(__name__).exception("문서 원본 파일 삭제 실패: document_id=%s", document_id)
    else:
        logging.getLogger(__name__).warning("검증 실패로 원본 파일 삭제 생략: document_id=%s", document_id)

class BulkDocumentGroupRequest(BaseModel):
    # 한 번의 요청에서 최대 200개까지. 문서 ID 중복은 허용하지 않는다.
    document_ids: list[int] = Field(min_length=1, max_length=200)


@router.post("/groups/{group_id}/documents")
def assign_many_documents_to_group(
    group_id: int,
    request: BulkDocumentGroupRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # 사용자의 개인 그룹만 지정할 수 있다. 전체/미분류는 실재 그룹이 아니다.
    group = db.scalar(select(DocumentGroup).where(
        DocumentGroup.doc_group_id == group_id,
        DocumentGroup.user_id == current_user.user_id,
    ))
    if group is None:
        raise HTTPException(404, "그룹을 찾을 수 없습니다.")

    ids = request.document_ids
    if any(document_id <= 0 for document_id in ids) or len(set(ids)) != len(ids):
        raise HTTPException(400, "문서 ID가 중복되거나 올바르지 않습니다.")

    # 요청된 모든 문서가 이 사용자 소유인지 확인한 뒤 단일 트랜잭션 실행
    matched_ids = set(db.scalars(select(Document.document_id).where(
        Document.document_id.in_(ids),
        Document.user_id == current_user.user_id,
        Document.processing_status != "deleted",
    )).all())
    if matched_ids != set(ids):
        raise HTTPException(404, "접근할 수 없는 문서가 포함되어 있습니다.")

    try:
        # 현재 UI에서는 문서 하나에 그룹 하나만 부여한다.
        # 다른 그룹에 포함된 문서를 선택하면 기존 그룹에서 대상 그룹으로 '이동'한다.
        db.execute(delete(DocumentGroupItem).where(
            DocumentGroupItem.document_id.in_(ids)
        ))
        db.add_all([
            DocumentGroupItem(document_id=document_id, doc_group_id=group_id)
            for document_id in ids
        ])
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(500, "문서 일괄 그룹 지정에 실패했습니다.") from exc

    return {"group_id": group_id, "updated_count": len(ids) }


@router.post("/{document_id}/process")
def process_uploaded_document(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    기존에 업로드된 PDF 문서를 처리하는 API.

    1. JWT로 인증된 사용자만 접근
    2. 사용자의 문서인지 검증
    3. PDF 텍스트 추출
    4. 텍스트 청킹
    5. MySQL에 청크 저장

    실제 처리 로직은 document_service에 위임한다.
    """

    return process_document(
        db=db,
        document_id=document_id,
        user_id=current_user.user_id
    )
