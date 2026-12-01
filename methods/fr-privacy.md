Federal Register documents published in the Monday-to-Sunday week before each email issued under the Privacy Act, the law on the records federal agencies keep about individuals: notices of new, changed and rescinded systems of records, computer matching programs, agencies' Privacy Act rules and exemptions, and Privacy Act guidance.

- Data: [every Federal Register document, with full text](https://huggingface.co/datasets/abigailhaddad/federal-register)
- Keyword screen: [topic patterns](https://github.com/abigailhaddad/federal-register/blob/main/src/fr_ai/topics/fr_privacy.py) on each document's title, abstract and action line; renewals of approved information collections (a new collection goes to Claude), meeting notices and HIPAA documents go to the full list only
- Claude: [prompts and settings](https://github.com/abigailhaddad/federal-register/blob/main/config/fr-privacy.yaml); [subject line](https://github.com/abigailhaddad/congress-common/blob/main/src/congress_common/subject.py)
- Checks: [code that verifies each sentence against the document](https://github.com/abigailhaddad/federal-register/blob/main/src/fr_ai/classify.py)
- Full lists: [every document the screen passed each week, and its decision](https://github.com/abigailhaddad/federal-register/tree/main/lists/fr-privacy)
