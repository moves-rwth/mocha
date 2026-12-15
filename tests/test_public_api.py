import unittest

import mocha


class PublicAPITests(unittest.TestCase):
    def test_wildcard_import_resolves_every_advertised_export(self) -> None:
        namespace = {}
        exec("from mocha import *", namespace)

        for name in mocha.__all__:
            with self.subTest(name=name):
                self.assertIs(namespace[name], getattr(mocha, name))


if __name__ == "__main__":
    unittest.main()
