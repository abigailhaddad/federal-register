Federal Register documents published in the Monday-to-Sunday week before each email about civilian nuclear energy: reactor licensing, Nuclear Regulatory Commission rules and guidance, the fuel cycle, spent fuel and waste, fusion energy, and the Energy Department's nuclear programs.

- Data: [every Federal Register document, with full text](https://huggingface.co/datasets/abigailhaddad/federal-register)
- Keyword screen: [topic patterns](https://github.com/abigailhaddad/federal-register/blob/main/src/fr_ai/topics/fr_nuclear.py) on each document's agency, title, abstract and action line; routine notices, renewals of approved information collections (a new collection goes to Claude), meeting notices, documents about nuclear weapons and notices published again go to the full list only
- Claude: [prompts and settings](https://github.com/abigailhaddad/federal-register/blob/main/config/fr-nuclear.yaml); [subject line](https://github.com/abigailhaddad/congress-common/blob/main/src/congress_common/subject.py)
- Checks: [code that verifies each sentence against the document](https://github.com/abigailhaddad/federal-register/blob/main/src/fr_ai/classify.py)
- Full lists: [every document the screen passed each week, and its decision](https://github.com/abigailhaddad/federal-register/tree/main/lists/fr-nuclear)
