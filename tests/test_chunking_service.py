
import unittest

from app.services.chunking_service import create_chunks


class TestChunking(unittest.TestCase):
    """
    청킹 서비스의 주요 동작을 검증한다.
    """

    def test_overlap_and_page_number(self):
        """
        overlap과 원본 페이지 번호가
        올바르게 유지되는지 확인한다.
        """

        result = create_chunks(
            [
                {
                    "page_number": 3,
                    "content": "abcdefghij"
                }
            ],
            chunk_size=6,
            overlap=2
        )

        # 내용이 올바르게 분할되었는지
        self.assertEqual(
            [x["content"] for x in result],
            ["abcdef", "efghij"]
        )

        # 페이지 번호 유지 여부
        self.assertEqual(
            [x["page_number"] for x in result],
            [3, 3]
        )

        # 청크 순서 유지 여부
        self.assertEqual(
            [x["chunk_index"] for x in result],
            [0, 1]
        )

    def test_invalid_overlap(self):
        """
        overlap이 chunk_size와 같으면
        ValueError가 발생해야 한다.
        """

        with self.assertRaises(ValueError):
            create_chunks(
                [],
                chunk_size=10,
                overlap=10
            )

    def test_empty_page(self):
        """
        텍스트가 없는 페이지에서는
        청크가 생성되지 않아야 한다.
        """

        result = create_chunks(
            [
                {
                    "page_number": 1,
                    "content": "  "
                }
            ]
        )

        self.assertEqual(result, [])


if __name__ == "__main__":
    unittest.main()
