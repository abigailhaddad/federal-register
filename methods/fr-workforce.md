Federal Register documents published in the Monday-to-Sunday week before each email that change or carry out the rules for the federal civilian workforce: hiring, pay, benefits, removals and layoffs, the civil service rules, the Senior Executive Service and federal labor relations.

- Data: [every Federal Register document, with full text](https://huggingface.co/datasets/abigailhaddad/federal-register)
- Keyword screen: [topic patterns](https://github.com/abigailhaddad/federal-register/blob/main/src/fr_ai/topics/fr_workforce.py) on each document's agency, title, abstract and action line; renewals of approved information collections (a new collection goes to Claude), Privacy Act notices from agencies other than OPM and performance review board lists go to the full list only
- Claude: [prompts and settings](https://github.com/abigailhaddad/federal-register/blob/main/config/fr-workforce.yaml); [subject line](https://github.com/abigailhaddad/congress-common/blob/main/src/congress_common/subject.py)
- Checks: [code that verifies each sentence against the document](https://github.com/abigailhaddad/federal-register/blob/main/src/fr_ai/classify.py)
- Full lists: [every document the screen passed each week, and its decision](https://github.com/abigailhaddad/federal-register/tree/main/lists/fr-workforce)
