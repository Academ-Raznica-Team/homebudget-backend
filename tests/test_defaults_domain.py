from unittest import TestCase

from app.domain.defaults import STARTER_ACCOUNTS, STARTER_CATEGORIES, missing_accounts, missing_categories


class DefaultsDomainTests(TestCase):
    def test_empty_and_repeated_setup(self):
        self.assertEqual(missing_accounts([]),list(STARTER_ACCOUNTS))
        self.assertEqual(missing_categories([]),list(STARTER_CATEGORIES))
        self.assertEqual(missing_accounts(list(STARTER_ACCOUNTS)),[])
        self.assertEqual(missing_categories(list(STARTER_CATEGORIES)),[])

    def test_existing_custom_names_and_types(self):
        self.assertEqual(missing_accounts([("Моя карта","CARD"),("наличные","BANK")]),[("Накопления","SAVINGS")])
        missing = missing_categories([("ПРОДУКТЫ","EXPENSE"),("Зарплата","EXPENSE")])
        self.assertNotIn(("Продукты","EXPENSE"),missing)
        self.assertIn(("Зарплата","INCOME"),missing)
