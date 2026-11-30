Federal Register documents from the week in the subject about how open the federal government is and the rules that keep officials honest: FOIA, public records and their disposal, classified information, whistleblowers, inspectors general, executive branch ethics, lobbying and foreign agents, and FEC rules on money in elections.

- Data: [every Federal Register document, with full text](https://huggingface.co/datasets/abigailhaddad/federal-register)
- Keyword screen: [topic patterns](https://github.com/abigailhaddad/federal-register/blob/main/src/fr_ai/topics/fr_transparency.py) on each document's title, abstract and action line, plus rules that amend a FOIA, records or ethics part of the regulations; information collections, Sunshine Act meeting notices, Privacy Act notices and technical changes (a new address, an official's new title) go to the full list only
- Claude: [prompts and settings](https://github.com/abigailhaddad/federal-register/blob/main/config/fr-transparency.yaml)
- Checks: [code that verifies each sentence against the document](https://github.com/abigailhaddad/federal-register/blob/main/src/fr_ai/classify.py)
- Full lists: [every document the screen passed each week, and its decision](https://github.com/abigailhaddad/federal-register/tree/main/lists/fr-transparency)
