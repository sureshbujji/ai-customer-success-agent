import unittest

from customer_success.errors import (
    ConfigError,
    CustomerSuccessError,
    InsufficientDataError,
    NotApprovedError,
    NotFoundError,
    ValidationError,
)


class TestErrors(unittest.TestCase):
    def test_all_errors_derive_from_base(self):
        for cls in (ConfigError, NotFoundError, ValidationError,
                    NotApprovedError, InsufficientDataError):
            self.assertTrue(issubclass(cls, CustomerSuccessError))
            self.assertTrue(issubclass(cls, Exception))

    def test_errors_carry_messages(self):
        err = NotApprovedError("play play-0001 is recommended")
        self.assertIn("play-0001", str(err))

    def test_distinct_types_are_catchable_separately(self):
        with self.assertRaises(NotFoundError):
            raise NotFoundError("missing")
        with self.assertRaises(ValidationError):
            raise ValidationError("bad input")


if __name__ == "__main__":
    unittest.main()
