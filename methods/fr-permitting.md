Federal Register documents published in the Monday-to-Sunday week before each email that change how federal environmental review and permitting work: agency NEPA procedures, categorical exclusions, actions by the Council on Environmental Quality and the Permitting Council, state NEPA assignments, and the notices that start or decide programmatic and major environmental impact statements.

- Data: [every Federal Register document, with full text](https://huggingface.co/datasets/abigailhaddad/federal-register)
- Keyword screen: [topic patterns](https://github.com/abigailhaddad/federal-register/blob/main/src/fr_ai/topics/fr_permitting.py) mostly on each document's title, abstract and action line, so the categorical-exclusion boilerplate in rules doesn't count; routine project notices go to the full list only
- Claude: [prompts and settings](https://github.com/abigailhaddad/federal-register/blob/main/config/fr-permitting.yaml); [subject line](https://github.com/abigailhaddad/congress-common/blob/main/src/congress_common/subject.py)
- Checks: [code that verifies each sentence against the document](https://github.com/abigailhaddad/federal-register/blob/main/src/fr_ai/classify.py)
- Full lists: [every document the screen passed each week, and its decision](https://github.com/abigailhaddad/federal-register/tree/main/lists/fr-permitting)
