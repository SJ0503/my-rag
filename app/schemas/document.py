from datetime import datetime

from pydantic import BaseModel, ConfigDict


class DocumentListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    document_id: int
    title: str
    original_filename: str
    file_type: str
    file_size: int
    processing_status: str
    created_at: datetime
