import asyncio
import io
import unittest
from time import time
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi import HTTPException
from PIL import Image

from src.api import ask, photos, server


class PhotoAndVoiceTests(unittest.TestCase):
    def test_photo_signature_binds_case_and_expiry(self):
        case, photo = uuid4(), uuid4()
        with patch.dict("os.environ", {"JAY_PHOTO_SECRET": "test-only"}):
            expiry = int(time()) + 500
            signature = photos.signed_path(case, photo, expiry).split("/")[-1]
            photos.verify_link(case, photo, expiry, signature)
            for changed_case, changed_time in [(uuid4(), expiry), (case, 1)]:
                with self.assertRaises(HTTPException):
                    photos.verify_link(changed_case, photo, changed_time, signature)

    def test_upload_clean_image(self):
        case, photo = uuid4(), uuid4()
        raw = io.BytesIO()
        Image.new("RGB", (12, 12)).save(raw, "PNG")

        async def stream():
            yield raw.getvalue()

        request = Mock()
        request.stream = stream
        with patch.object(photos, "verify_link"), patch.object(photos, "object_url"), patch.object(
                photos.requests, "post", return_value=Mock(ok=True)) as save:
            result = asyncio.run(photos.upload(case, photo, 1, "test", request))
            self.assertEqual(result["status"], "received")
            self.assertEqual(save.call_args.kwargs["headers"]["x-upsert"], "false")
            self.assertEqual(Image.open(io.BytesIO(save.call_args.kwargs["data"])).format, "JPEG")

    def test_voice_and_operator_use_same_review(self):
        rule = {"answer": "Speak to the technician.", "source": "Manual A, p7",
                "case_id": "sample", "escalate": True}
        rules = {"m-1 e08": rule}
        with patch.object(ask, "REVIEWED_RULES", rules), patch.object(server, "REVIEWED_RULES", rules), \
                patch.object(ask, "_require_bearer"), patch.object(ask, "_log_query") as log, \
                patch.object(server, "auth", return_value=True), patch.object(server.vault_sync, "get_commit_hash", return_value="sample"):
            operator = asyncio.run(ask.ask(ask.AskRequest(question="M-1 E08")))
            voice = asyncio.run(server.search(server.SearchRequest(query="M-1 E08", agent_id="jay")))
            self.assertTrue(operator["escalate"])
            self.assertIn(operator["say_now"], voice.context)
            log.assert_called_once()
