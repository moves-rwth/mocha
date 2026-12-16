import unittest

import mocha
from mocha.algorithms import bisimulation, paige_tarjan


class PublicAPITests(unittest.TestCase):
    def test_bisimulation_package_exports_paige_tarjan(self) -> None:
        for name in bisimulation.paige_tarjan.__all__:
            with self.subTest(name=name):
                implementation = getattr(bisimulation.paige_tarjan, name)
                self.assertIs(getattr(bisimulation, name), implementation)
                self.assertIs(getattr(paige_tarjan, name), implementation)
                self.assertIs(getattr(mocha, name), implementation)

    def test_wildcard_import_resolves_every_advertised_export(self) -> None:
        namespace = {}
        exec("from mocha import *", namespace)

        for name in mocha.__all__:
            with self.subTest(name=name):
                self.assertIs(namespace[name], getattr(mocha, name))


if __name__ == "__main__":
    unittest.main()
