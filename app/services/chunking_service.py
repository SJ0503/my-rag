
"""
Lenary 문서 청킹 서비스 v2.

목적:
- 문서의 페이지 정보 보존
- 장/절 제목 인식
- 문단과 문장 단위 분할
- 긴 문장은 공백 기준으로 추가 분할
- 인접 청크 사이의 문맥 일부 유지

향후 AI 티처의 RAG 검색 및 커리큘럼 생성에 활용한다.
"""

import re


# 장, 절 및 Markdown 제목을 인식하는 정규식
# 예:
#   제1장 회사 소개
#   제2절 업무 처리
#   1.1 업무 개요
#   ## 업무 절차
#
# "1. 접수" 형태의 일반 순서 목록은 제목으로
# 잘못 분류할 위험이 있어 현재 제외한다.
_HEADING = re.compile(
    r"^(?:"
    r"#{1,6}\s+.+|"
    r"제\s*\d+\s*[장절]\s*.+|"
    r"\d+(?:\.\d+)+\s+.+"
    r")$"
)

# 마침표, 물음표, 느낌표 뒤의 공백을
# 문장 분리 후보로 활용한다.
_SENTENCE_BOUNDARY = re.compile(
    r"(?<=[.!?。！？])\s+"
)


def _pieces(
    text: str,
    limit: int,
    overlap: int
) -> list[str]:
    """
    긴 문단을 문장 단위로 나눈다.

    문장 하나가 limit보다 길면
    공백을 우선 이용하여 추가 분할한다.
    """

    sentences = _SENTENCE_BOUNDARY.split(
        text.strip()
    )

    result = []

    for sentence in sentences:
        sentence = sentence.strip()

        # 최대 크기보다 짧은 문장
        if len(sentence) <= limit:
            if sentence:
                result.append(sentence)
            continue

        # 문장 하나가 너무 긴 경우
        start = 0

        while start < len(sentence):

            end = min(
                start + limit,
                len(sentence)
            )

            # 가능하면 단어 중간에서 자르지 않음
            if end < len(sentence):
                space = sentence.rfind(
                    " ",
                    start + 1,
                    end + 1
                )

                if space > start:
                    end = space

            part = sentence[start:end].strip()

            if part:
                result.append(part)

            if end >= len(sentence):
                break

            # 긴 문장 내부의 일부 문맥 유지
            start = max(
                start + 1,
                end - overlap
            )

    return result


def _blocks(text: str):
    """
    원본 텍스트를 문단과 제목으로 구분한다.

    빈 줄은 문단 경계로 사용하고,
    제목 형식에 해당하는 줄은 별도 분리한다.
    """

    buffer = []

    # Windows 개행을 일반 개행으로 통일
    lines = text.replace(
        "\r\n", "\n"
    ).split("\n")

    for raw_line in lines:
        line = raw_line.strip()

        # 빈 줄이면 현재 문단 종료
        if not line:

            if buffer:
                yield (
                    "paragraph",
                    "\n".join(buffer)
                )

                buffer.clear()

            continue

        # 제목인지 확인
        is_heading = (
            len(line) <= 100
            and _HEADING.fullmatch(line)
        )

        if is_heading:

            # 제목 이전 문단 정리
            if buffer:
                yield (
                    "paragraph",
                    "\n".join(buffer)
                )

                buffer.clear()

            yield ("heading", line)

        else:
            buffer.append(line)

    # 마지막 문단 반환
    if buffer:
        yield (
            "paragraph",
            "\n".join(buffer)
        )


def create_chunks(
    pages: list[dict],
    chunk_size: int = 800,
    overlap: int = 120
) -> list[dict]:
    """
    페이지별 텍스트를 청크로 변환한다.

    Args:
        pages:
            PDF에서 추출한 페이지 정보

        chunk_size:
            청크 최대 문자 수 (기본 800)

        overlap:
            중복 문맥의 최대 문자 수 (기본 120)

    Returns:
        document_chunks 테이블에 저장할
        청크 딕셔너리 리스트
    """

    # 1. 입력값 검증
    if chunk_size <= 0:
        raise ValueError(
            "chunk_size는 양수여야 합니다."
        )

    if not 0 <= overlap < chunk_size:
        raise ValueError(
            "overlap은 0 이상 "
            "chunk_size 미만이어야 합니다."
        )

    chunks = []

    # 현재 문서의 제목 또는 섹션
    section = None

    # 2. 페이지별 청킹
    for page in pages:

        page_number = page["page_number"]
        content = page["content"]

        if not content.strip():
            continue

        current = []

        # 현재 청크를 결과 리스트에 저장
        def emit():
            if current:
                chunks.append({
                    "chunk_index": len(chunks),
                    "page_number": page_number,
                    "content": "\n\n".join(current),
                    "section_title": section,
                    # 토큰 수는 임베딩 모델 확정 후 계산
                    "token_count": None,
                })

                current.clear()

        # 3. 문단과 제목 순회
        for kind, block in _blocks(content):

            # 제목이 나오면 이전 청크 종료
            if kind == "heading":
                emit()

                section = block.lstrip(
                    "# "
                ).strip()

            # 4. 문단을 문장 단위로 분할
            for part in _pieces(
                block,
                chunk_size,
                overlap
            ):

                combined = "\n\n".join([
                    *current,
                    part
                ])

                # 다음 문장을 넣으면 크기가 초과하는 경우
                if current and len(combined) > chunk_size:

                    # 이전 청크의 마지막 완전한 구간
                    tail = (
                        current[-1]
                        if len(current[-1]) <= overlap
                        else None
                    )

                    emit()

                    # 여유가 있으면 문맥 일부 중복
                    if (
                        tail
                        and len(tail) + 2 + len(part)
                        <= chunk_size
                    ):
                        current.append(tail)

                current.append(part)

        # 페이지 마지막 청크 저장
        emit()

    return chunks
