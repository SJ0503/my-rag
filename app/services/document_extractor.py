
"""
PDF 문서 텍스트 추출 서비스.

역할:
1. PDF 파일 존재 여부 확인
2. PDF 파일 형식 확인
3. 페이지별 텍스트 추출
4. 페이지 번호와 추출 텍스트 반환

이미지로만 구성된 스캔 PDF의 OCR은 추후 구현한다.
"""

from pathlib import Path

import pymupdf


def extract_pdf_text(file_path: str | Path) -> list[dict]:
    """
    PDF 파일에서 페이지별 텍스트를 추출한다.

    Args:
        file_path:
            서버에 저장된 PDF 파일 경로

    Returns:
        [
            {
                "page_number": 1,
                "content": "추출된 텍스트"
            }
        ]

    Raises:
        FileNotFoundError: 파일이 존재하지 않을 때
        ValueError: 지원하지 않는 형식이거나
                    추출 가능한 텍스트가 없을 때
    """

    # 문자열 또는 Path 객체를 Path로 통일
    path = Path(file_path)

    # 1. 파일 존재 여부 확인
    if not path.is_file():
        raise FileNotFoundError(
            f"PDF 파일을 찾을 수 없습니다: {path}"
        )

    # 2. PDF 확장자 확인
    if path.suffix.lower() != ".pdf":
        raise ValueError(
            "PDF 파일만 처리할 수 있습니다."
        )

    # 추출된 페이지 정보를 저장할 리스트
    pages: list[dict] = []

    # 3. PDF 파일 열기
    with pymupdf.open(str(path)) as pdf:

        # 각 페이지 순회
        for i, page in enumerate(pdf):

            # 페이지에서 텍스트 추출
            # sort=True: 읽기 순서에 가깝게 정렬
            content = page.get_text(
                "text",
                sort=True
            ).strip()

            # 텍스트가 없는 페이지는 제외
            if content:

                pages.append({
                    # PDF 페이지 번호는 1부터 시작
                    "page_number": i + 1,

                    # 실제 추출한 텍스트
                    "content": content
                })

    # 4. 추출 가능한 텍스트가 없는 경우
    if not pages:
        raise ValueError(
            "추출 가능한 텍스트가 없습니다. "
            "스캔 PDF 여부를 확인하세요."
        )

    # 5. 추출 결과 반환
    return pages
