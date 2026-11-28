import os
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from src.api import crew


class OwnerQuestionTests(unittest.TestCase):
    def setUp(self):
        self.item = crew.OwnerQuestion(case_ref="case-11", scope="Van collection",
                                       question="Can Saturday collections be arranged?")

    @patch.object(crew, "send_for_review")
    def test_submits_scoped_question(self, dispatch):
        with patch.dict(os.environ, {"CREW_OUTCOME_TOKEN_MAX": "sample"}):
            result = crew.owner_question("max", self.item, "Bearer sample")
        dispatch.assert_called_once_with("crew-question.yml", "max", self.item.model_dump())
        self.assertEqual(result["status"], "queued_for_gaffer")

    @patch.object(crew, "send_for_review")
    def test_other_agent_cannot_submit(self, dispatch):
        with patch.dict(os.environ, {"CREW_OUTCOME_TOKEN_TOM": "tom-only"}):
            with self.assertRaises(HTTPException) as error:
                crew.owner_question("tom", self.item, "Bearer other")
        self.assertEqual(error.exception.status_code, 401)
        dispatch.assert_not_called()
