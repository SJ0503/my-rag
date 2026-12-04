
"""
문서 텍스트 청킹 서비스.

역할:
1. 페이지별 텍스트 입력
2. 지정한 문자 수로 텍스트 분할
3. 인접 청크 간 일부 내용 중복
4. 청크 번호와 원본 페이지 번호 저장

향후 제목, 문단, 의미 기반 청킹으로 확장할 예정.
"""


def create_chunks(
    pages: list[dict],
    chunk_size: int = 800,
    overlap: int = 120
) -> list[dict]:
    """
    추출한 텍스트를 청크 단위로 분할한다.

    Args:
        pages:
            document_extractor에서 추출한 페이지 리스트

        chunk_size:
            청크 하나의 최대 문자 수

        overlap:
            인접 청크 사이에 겹치는 문자 수

    Returns:
        청크 정보가 담긴 리스트
    """

    # 1. 청크 크기 검사
    if chunk_size <= 0:
        raise ValueError(
            "chunk_size는 양수여야 합니다."
        )

    # 2. 중복 범위 검사
    if not 0 <= overlap < chunk_size:
        raise ValueError(
            "overlap은 0 이상 "
            "chunk_size 미만이어야 합니다."
        )

    # 생성된 청크 저장
    chunks: list[dict] = []

    # 3. 페이지별로 처리
    for page in pages:

        content = page["content"]

        # 빈 페이지는 건너뛰기
        if not content.strip():
            continue

        # 청킹 시작 위치
        start = 0

        while start < len(content):

            # 현재 청크의 끝 위치
            end = min(
                start + chunk_size,
                len(content)
            )

            # 현재 범위의 텍스트 추출
            piece = content[start:end].strip()

            if piece:

                chunks.append({
                    # 전체 문서 기준 청크 번호
                    "chunk_index": len(chunks),

                    # 원본 PDF 페이지 번호
                    "page_number": page["page_number"],

                    # 분할된 텍스트
                    "content": piece,

                    # 현재 버전에서는 제목 추출 안 함
                    "section_title": None,

                    # 문자 수와 토큰 수는 다르므로
                    # 토큰 계산 전까지 None 사용
                    "token_count": None,
                })

            # 페이지 끝에 도달하면 종료
            if end == len(content):
                break

            # overlap만큼 이전 내용 중복
            start = end - overlap

    return chunks
