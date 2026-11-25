
from pathlib import Path
from uuid import uuid4

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    UploadFile,
)

from app.dependencies import get_current_user
from app.models.user import User


router = APIRouter(
    prefix="/documents",
    tags=["Documents"],
)

# 백엔드 프로젝트의 uploads 폴더
UPLOAD_DIR = (
    Path(__file__).resolve().parents[2] / "uploads"
)

ALLOWED_EXTENSIONS = {
    ".pdf",
    ".docx",
    ".pptx",
}

MAX_FILE_SIZE = 20 * 1024 * 1024
CHUNK_SIZE = 1024 * 1024


@router.post("/upload", status_code=201)
def upload_document(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
):
    # 1. 파일 확장자 검사
    original_name = Path(
        file.filename or "unknown"
    ).name

    extension = Path(original_name).suffix.lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=415,
            detail="지원하지 않는 파일 형식입니다.",
        )

    # 2. JWT로 확인한 사용자별 디렉터리 생성
    user_dir = UPLOAD_DIR / str(current_user.user_id)
    user_dir.mkdir(parents=True, exist_ok=True)

    # 3. 실제 저장 파일명은 UUID 사용
    upload_id = uuid4().hex
    storage_name = f"{upload_id}{extension}"
    file_path = user_dir / storage_name

    # 4. 파일을 작은 단위로 읽어 저장
    size = 0

    try:
        with file_path.open("wb") as output:
            while True:
                chunk = file.file.read(CHUNK_SIZE)

                if not chunk:
                    break

                size += len(chunk)

                if size > MAX_FILE_SIZE:
                    raise HTTPException(
                        status_code=413,
                        detail="20MB를 초과하는 파일입니다.",
                    )

                output.write(chunk)

    except Exception:
        # 저장 중 실패하면 불완전한 파일 제거
        file_path.unlink(missing_ok=True)
        raise

    finally:
        file.file.close()

    # 5. 테스트용 응답
    return {
        "upload_id": upload_id,
        "filename": original_name,
        "size_bytes": size,
        "status": "uploaded",
    }
