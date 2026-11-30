"""문서 목록과 문서 그룹 API 응답/요청 스키마."""
from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class DocumentListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    document_id: int
    title: str
    original_filename: str
    file_type: str
    file_size: int
    processing_status: str
    created_at: datetime
    # 각 문서가 속한 그룹 ID. 현재 앱 UI는 그룹 하나만 선택하도록 제공한다.
    group_ids: list[int] = Field(default_factory=list)


class DocumentGroupResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    doc_group_id: int
    group_name: str


class GroupNameRequest(BaseModel):
    group_name: str = Field(min_length=1, max_length=100)


class DocumentGroupAssignment(BaseModel):
    # null이면 문서를 미분류로 되돌린다.
    group_id: int | None = None
