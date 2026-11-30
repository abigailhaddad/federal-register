Federal Register documents published in the week named in the subject line issued under the Privacy Act, the law on the records federal agencies keep about individuals: notices of new, changed and rescinded systems of records, computer matching programs, agencies' Privacy Act rules and exemptions, and Privacy Act guidance.

- Data: [every Federal Register document, with full text](https://huggingface.co/datasets/abigailhaddad/federal-register)
- Keyword screen: [topic patterns](https://github.com/abigailhaddad/federal-register/blob/main/src/fr_ai/topics/fr_privacy.py) on each document's title, abstract and action line; information collections, meeting notices and HIPAA documents go to the full list only
- Claude: [prompts and settings](https://github.com/abigailhaddad/federal-register/blob/main/config/fr-privacy.yaml)
- Checks: [code that verifies each sentence against the document](https://github.com/abigailhaddad/federal-register/blob/main/src/fr_ai/classify.py)
- Full lists: [every document the screen passed each week, and its decision](https://github.com/abigailhaddad/federal-register/tree/main/lists/fr-privacy)
