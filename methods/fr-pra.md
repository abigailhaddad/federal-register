Federal Register documents published in the Monday-to-Sunday week before each email about new federal information collections (forms, surveys, applications and reporting requirements an agency asks OMB to approve for the first time) and about the Paperwork Reduction Act itself.

- Data: [every Federal Register document, with full text](https://huggingface.co/datasets/abigailhaddad/federal-register)
- Keyword screen: [topic patterns](https://github.com/abigailhaddad/federal-register/blob/main/src/fr_ai/topics/fr_pra.py) on each document's title, abstract and action line, then each notice's own text decides whether the collection is new; extensions, revisions and reinstatements of approved collections go to the full list only, and a collection's two notices in the same week are listed once
- Claude: [prompts and settings](https://github.com/abigailhaddad/federal-register/blob/main/config/fr-pra.yaml); [subject line](https://github.com/abigailhaddad/congress-common/blob/main/src/congress_common/subject.py)
- Checks: [code that verifies each sentence against the document](https://github.com/abigailhaddad/federal-register/blob/main/src/fr_ai/classify.py)
- Full lists: [every document the screen passed each week, and its decision](https://github.com/abigailhaddad/federal-register/tree/main/lists/fr-pra)
