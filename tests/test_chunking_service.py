
import unittest

from app.services.chunking_service import create_chunks


class TestChunking(unittest.TestCase):

    def test_overlap_and_page_number(self):
        """긴 문자열의 분할과 페이지 번호 확인"""

        result = create_chunks(
            [{"page_number": 3, "content": "abcdefghij"}],
            chunk_size=6,
            overlap=2
        )

        self.assertEqual(
            [x["content"] for x in result],
            ["abcdef", "efghij"]
        )

        self.assertEqual(
            [x["page_number"] for x in result],
            [3, 3]
        )

    def test_invalid_overlap(self):
        """잘못된 overlap 값 검증"""

        with self.assertRaises(ValueError):
            create_chunks(
                [],
                chunk_size=10,
                overlap=10
            )

    def test_empty_page(self):
        """빈 페이지 처리 검증"""

        result = create_chunks([
            {"page_number": 1, "content": " "}
        ])

        self.assertEqual(result, [])

    def test_heading_detection(self):
        """제목 인식 및 섹션 정보 확인"""

        pages = [{
            "page_number": 1,
            "content": (
                "제1장 회사 소개\n"
                "회사의 조직과 업무를 설명합니다."
            )
        }]

        result = create_chunks(pages)

        self.assertEqual(
            result[0]["section_title"],
            "제1장 회사 소개"
        )

    def test_page_preservation(self):
        """청크가 원본 페이지를 유지하는지 확인"""

        pages = [
            {"page_number": 1, "content": "첫 번째 페이지입니다."},
            {"page_number": 2, "content": "두 번째 페이지입니다."}
        ]

        result = create_chunks(pages)

        self.assertEqual(
            [x["page_number"] for x in result],
            [1, 2]
        )

    def test_chunk_size_limit(self):
        """모든 청크가 최대 크기 이내인지 확인"""

        pages = [{
            "page_number": 1,
            "content": "업무 절차를 설명합니다. " * 100
        }]

        result = create_chunks(
            pages,
            chunk_size=200,
            overlap=30
        )

        self.assertTrue(
            all(len(x["content"]) <= 200 for x in result)
        )

        self.assertTrue(len(result) > 1)


if __name__ == "__main__":
    unittest.main()
