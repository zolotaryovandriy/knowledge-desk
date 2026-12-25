import unittest

from app.retrieval import search, split_text, tokenize


class RetrievalTests(unittest.TestCase):
    def test_chunk_boundaries_and_overlap(self):
        text = " ".join(f"word{i}" for i in range(1, 13))
        chunks = split_text(text, size=5, overlap=2)
        self.assertEqual(chunks, [
            "word1 word2 word3 word4 word5",
            "word4 word5 word6 word7 word8",
            "word7 word8 word9 word10 word11",
            "word10 word11 word12",
        ])

    def test_ocr_like_whitespace_preserved(self):
        self.assertEqual(split_text("   first\n second     third", size=2, overlap=0),
                         ["first\n second", "third"])
        self.assertEqual(split_text("   "), [])

    def test_invalid_overlap(self):
        with self.assertRaises(ValueError):
            split_text("a b c", size=3, overlap=3)

    def test_unicode_and_stop_words(self):
        self.assertEqual(tokenize("How are REFUNDS processed Час?"), ["refund", "processed", "час"])

    def test_bm25_order_and_zero_score_exclusion(self):
        chunks = [
            {"document_id": "a", "position": 1, "title": "Support", "text": "Customer support hours"},
            {"document_id": "b", "position": 1, "title": "Refund policy", "text": "Refunds take 5 days"},
            {"document_id": "c", "position": 1, "title": "Shipping", "text": "Parcel delivery"},
        ]
        self.assertEqual([c["document_id"] for c in search(chunks, "how do refunds work?")], ["b"])
        self.assertEqual(search(chunks, "the and is"), [])
        self.assertEqual(search(chunks, "volcano"), [])
