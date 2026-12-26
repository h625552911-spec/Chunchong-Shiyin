# SPDX-License-Identifier: MPL-2.0
import base64
import hashlib
import http.client
import io
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from src import music_component as client


class MusicComponentTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())) / "optional"
        self.enterContext(patch.object(client, "ROOT", self.root))
        self.fetch = self.enterContext(patch.object(client.urllib.request, "urlopen"))

    def test_installs_only_pinned_members_once_then_rejects_corruption(self):
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode="w:gz") as archive:
            for name in ("package/src/lib.js", "package/../../unexpected.js"):
                item = tarfile.TarInfo(name)
                item.size = 3
                archive.addfile(item, io.BytesIO(b"abc"))
        raw = stream.getvalue()
        self.fetch.return_value = io.BytesIO(raw)
        with patch.object(client, "FILES", {"src/lib.js": hashlib.sha256(b"abc").hexdigest()}), \
             patch.object(client, "INTEGRITY", base64.b64encode(hashlib.sha512(raw).digest())):
            self.assertFalse(client.ready())
            self.assertEqual(client.prepare(), "")
            self.assertTrue(client.ready())
            self.assertFalse(list(self.root.parent.rglob("unexpected.js")))
            self.assertEqual(client.prepare(), "")
            (client.location() / "src/lib.js").write_bytes(b"bad")
            self.assertFalse(client.ready())
            self.assertIn("损坏", client.prepare())
            self.fetch.assert_called_once_with(client.URL, timeout=12)

    def test_invalid_or_oversized_payload_and_offline_do_not_install(self):
        self.fetch.side_effect = [io.BytesIO(b"bad"), io.BytesIO(b"x" * (client.LIMIT+1)), OSError()]
        for reason in ("校验", "校验", "获取失败"):
            self.assertIn(reason, client.prepare())
            self.assertFalse(client.location().exists())

    def test_no_network_during_readiness_check(self):
        self.assertFalse(client.ready())
        self.assertFalse(self.root.exists())
        self.fetch.assert_not_called()

    def test_truncated_response_is_a_nonfatal_warning(self):
        read = self.fetch.return_value.__enter__.return_value.read
        read.side_effect = http.client.IncompleteRead(b"partial")
        self.assertIn("获取失败", client.prepare())
        self.assertFalse(client.location().exists())
