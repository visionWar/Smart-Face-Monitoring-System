import sys
import unittest
from pathlib import Path

from pymongo.uri_parser import parse_uri

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from manage import cluster_address, connection_string  # noqa: E402

HOST = "cluster0.ab1cd.mongodb.net"


class ManageTest(unittest.TestCase):
    def test_address_is_found_in_messy_pastes(self):
        full = f"mongodb+srv://someone:<db_password>@{HOST}/?appName=Cluster0"
        for pasted in (full, f'MONGODB_URI="{full}"', full + full, HOST):
            self.assertEqual(cluster_address(pasted), HOST)
        self.assertIsNone(cluster_address("hello"))

    def test_awkward_password_still_makes_a_valid_string(self):
        uri = connection_string(HOST, "facemonitor", "p@ss/w:rd?#%")
        # Checks the format without looking the address up on the network.
        plain = uri.replace("mongodb+srv://", "mongodb://")
        parsed = parse_uri(plain)
        self.assertEqual(parsed["password"], "p@ss/w:rd?#%")
        self.assertEqual(parsed["nodelist"], [(HOST, 27017)])


if __name__ == "__main__":
    unittest.main()
