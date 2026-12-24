import unittest

from . import mask_email, mask_phone, mask_text


class MaskingTests(unittest.TestCase):
    def test_phone(self):
        self.assertEqual(mask_phone("13812345678"), "138****5678")

    def test_prefix(self):
        for fn in (mask_phone, mask_text):
            self.assertEqual(fn("+8619912345678"), "+86199****5678")

    def test_multiple(self):
        self.assertEqual(mask_text("13812345678 和 +8613912345678"),
                         "138****5678 和 +86139****5678")

    def test_invalid_numbers(self):
        for value in ("12345678901", "1381234567", "138 1234 5678"):
            self.assertEqual(mask_text(value), value)

    def test_long_numbers(self):
        for value in ("013812345678", "138123456780", "8613812345678"):
            self.assertEqual(mask_text(value), value)

    def test_single_values_only(self):
        self.assertEqual(mask_phone("电话13812345678"), "电话13812345678")
        self.assertEqual(mask_email("邮箱alice@example.com"), "邮箱alice@example.com")

    def test_email(self):
        self.assertEqual(mask_email("alice@example.com"), "a***@example.com")

    def test_short_local(self):
        self.assertEqual(mask_email("x@mail.example.co.cn"), "***@mail.example.co.cn")

    def test_tags(self):
        self.assertEqual(mask_email("A.b_c+tag@My-Domain.COM"), "A***@My-Domain.COM")

    def test_invalid_email(self):
        self.assertEqual(mask_email("a@localhost"), "a@localhost")
        for value in ("a@localhost", "a..b@example.com", "a@-abc.com"):
            self.assertEqual(mask_text(value), value)

    def test_markdown_email(self):
        for marker in ("*", "**", "***"):
            with self.subTest(marker=marker):
                source = f"邮箱{marker}alice@example.com{marker}，{marker}x@13812345678.com{marker}"
                expected = f"邮箱{marker}a***@example.com{marker}，{marker}***@13812345678.com{marker}"
                self.assertEqual(mask_text(source), expected)
                self.assertEqual(mask_text(expected), expected)

    def test_markdown_multiple_emails(self):
        for marker in ("*", "**", "***"):
            with self.subTest(marker=marker):
                source = "x@13812345678.com, alice+tag@example.org 和 bob@b.cn"
                masked = "***@13812345678.com, a***@example.org 和 b***@b.cn"
                expected = f"前{marker}{masked}{marker}后"
                self.assertEqual(mask_text(f"前{marker}{source}{marker}后"), expected)
                self.assertEqual(mask_text(expected), expected)

    def test_bold_emails_around_masked_email(self):
        for stars in ("***", "****", "*****", "******"):
            with self.subTest(stars=stars):
                source = f"**alice@example.com and {stars}@b.cn and bob@example.com**"
                expected = f"**a***@example.com and {stars}@b.cn and b***@example.com**"
                self.assertEqual(mask_text(source), expected)
                self.assertEqual(mask_text(expected), expected)

    def test_markdown_mixed_contacts(self):
        source = "***alice@example.com 和 13812345678，\nx@13912345678.cn***"
        expected = "***a***@example.com 和 138****5678，\n***@13912345678.cn***"
        self.assertEqual(mask_text(source), expected)
        self.assertEqual(mask_text(expected), expected)

    def test_unpaired_stars(self):
        self.assertEqual(mask_text("*alice@example.com 和 *bob@example.com*"),
                         "*alice@example.com 和 *b***@example.com*")
        for value in ("*alice@example.com", "**alice@example.com*", "a*b@example.com"):
            self.assertEqual(mask_text(value), value)

    def test_numeric_local(self):
        self.assertEqual(mask_text("13812345678@example.com"), "1***@example.com")

    def test_mixed(self):
        self.assertEqual(mask_text("邮箱alice@example.com，电话13812345678"),
                         "邮箱a***@example.com，电话138****5678")

    def test_punctuation(self):
        self.assertEqual(mask_text("a@b.cn, bob@a.org."), "***@b.cn, b***@a.org.")

    def test_repeat(self):
        expected = "***@13812345678.com a***@a.cn 138****5678"
        masked = mask_text("x@13812345678.com ab@a.cn 13812345678")
        self.assertEqual(masked, expected)
        self.assertEqual(mask_text(masked), expected)

    def test_no_match(self):
        for value in ("", "普通文本"):
            self.assertEqual(mask_text(value), value)

    def test_types(self):
        for fn in (mask_phone, mask_email, mask_text):
            for value in (None, 123, b"abc", []):
                with self.assertRaises(TypeError):
                    fn(value)
