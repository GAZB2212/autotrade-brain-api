## Review a call

Use the existing operator queue at GET /gaps. A technician can submit a correction through the interactive API at /docs (POST /ask/{case_id}/review). Supply the separate reviewer bearer token. Use the logged query UUID and remove customer details from all submitted examples. The dispatcher verifies the case exists and sends only the technician's inputs to GitHub. Operators retain their existing ability to flag a case.

For knowledge, enter a self-contained question with the applicable machine model, the exact spoken answer, its source, a similar question it must not match, and whether a transfer is required. The workflow builds a versioned rule, replays the corpus and opens a PR. Review the source and the model scope. Merge and redeploy to activate. Revert and redeploy to withdraw. Matching ignores whitespace and case only. A different model, code or phrasing falls through to normal retrieval. Corrections are shared by /ask and Jay's /search calls with a self-contained query (empty context). A context-bearing search uses the existing vault retrieval.

For software, describe a reproducible failure and expected behaviour. The repair workflow produces a code patch and replays it in a separate job. A maintainer reviews the patch and replay result before applying it. The workflow can also start from an issue labelled jay-repair by a maintainer. Label only reviewed, anonymised issues. There is no automatic production release.

## Activation

Merge these workflows to main, enable GitHub Actions and allow Actions to create pull requests. Set OPENAI_API_KEY as an Actions secret for software repairs. Set JAY_REVIEW_TOKEN and JAY_WORKFLOW_TOKEN on the API server. Scope the workflow token to this repository with Actions write access. The API uses its existing Supabase operator query credentials. Deploy the API after changes. The two workflows also support manual runs in GitHub. No example technical advice ships as an active rule.

Run python -m unittest discover -s tests -v to replay locally. Before routing customer calls, use a test line to verify the configured voice agent sends the full model and question and handles the transfer response.

## SMS photo tools

Create a private Supabase Storage bucket named jay-case-photos and set the case retention policy. Configure TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_SMS_FROM (UK SMS-capable sender), JAY_PHOTO_ORIGIN (public HTTPS API origin) and JAY_PHOTO_SECRET (random signing key). Disable access logging of upload link signatures at the ingress and app server. Register the authenticated endpoints as ElevenLabs server tools. A logged /ask ID is required; /search alone does not create a case.

During the call, confirm the caller's mobile number, then POST /ask/{case_id}/photos with mobile in UK international format. Store the returned photo_id in the conversation. Send one invite per requested photo. Only the upload link is public. It expires after 30 minutes. Once the caller confirms upload, POST /ask/{case_id}/photos/{photo_id}/read and ask the caller to verify the transcription before including it in a full technical question. The review client can GET the same photo using the authenticated photo endpoint. Vision output is a provisional reading; attach the reading to the call transcript if it will be reviewed later. Test a real SMS upload and an unreadable plate on a test line before enabling customer calls.
