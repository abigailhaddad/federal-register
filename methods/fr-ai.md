Federal Register documents from the week in the subject that bear on the safety or security of AI and what it depends on or enables: AI systems and their use, chip export controls and the CHIPS Act, data centers built for AI, critical-infrastructure cybersecurity, AI-enabled biological risk, and autonomy.

- Data: [every Federal Register document, with full text](https://huggingface.co/datasets/abigailhaddad/federal-register)
- Keyword screen: [topic patterns](https://github.com/abigailhaddad/federal-register/blob/main/src/fr_ai/patterns.py), plus a small random sample of what they miss
- Claude: [prompts and settings](https://github.com/abigailhaddad/federal-register/blob/main/config/fr-ai.yaml)
- Checks: [code that verifies each sentence against the document](https://github.com/abigailhaddad/federal-register/blob/main/src/fr_ai/classify.py)
- Full lists: [every document Claude read each week, and its decision](https://github.com/abigailhaddad/federal-register/tree/main/lists)
