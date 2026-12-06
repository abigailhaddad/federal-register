# federal-register

A daily mirror of the whole Federal Register on Hugging Face, and the weekly email "AI news in the Federal Register", plus other Federal Register topics listed below.

## Links

- Data: [huggingface.co/datasets/abigailhaddad/federal-register](https://huggingface.co/datasets/abigailhaddad/federal-register) (coverage and completeness checks are in its `checks/` folder)
- Email archive and sign-up: [data-stories.abigailhaddad.com/fr-ai](https://data-stories.abigailhaddad.com/fr-ai/)
- How the email is made: [data-stories.abigailhaddad.com/fr-ai/#how](https://data-stories.abigailhaddad.com/fr-ai/#how)

## How it works

- Mirror: [`src/fr_mirror/`](src/fr_mirror/), run by [`mirror-daily.yml`](.github/workflows/mirror-daily.yml) and [`mirror-backfill.yml`](.github/workflows/mirror-backfill.yml); an independent check against GPO's issue files is [`checks/govinfo_sample.py`](checks/govinfo_sample.py)
- Email: [`src/fr_ai/`](src/fr_ai/), run by [`fr-ai-weekly.yml`](.github/workflows/fr-ai-weekly.yml)
- Keyword screen: [`src/fr_ai/patterns.py`](src/fr_ai/patterns.py)
- Prompts and settings: [`config/fr-ai.yaml`](config/fr-ai.yaml); the email goes to the Buttondown tag `AI news`
- Pick rules every topic shares (corrections, codes and acronyms): [`config/common/pick_rules.yaml`](config/common/pick_rules.yaml)
- Model check against known positives and negatives: [`src/fr_ai/evaluate.py`](src/fr_ai/evaluate.py), run by [`fr-ai-eval.yml`](.github/workflows/fr-ai-eval.yml)
- Outputs kept in the repo: [`posts/`](posts/) (editions for the site), [`lists/`](lists/) (each edition's full list), [`exploration/`](exploration/) (sampling log)

Real sends happen only when the repository variable `SEND_ENABLED` is `true`. A send is held (saved as a draft, and the run fails) when `ANTHROPIC_API_KEY` is missing, or when a model call fails after its retries (the subject line's included). One document that can't be fetched, or that the model declines, doesn't hold the send: it goes out as a plain line and is logged, and the send holds only if more than half of the items fail. A week with nothing to email fails the same way instead of passing quietly.

## Other topics

The same code runs other Federal Register topics, each from its own `config/<slug>.yaml` and screen module, picked with `fr-ai --topic <slug>` (default `fr-ai`). The weekly schedule runs every topic, each as its own job, so one failing doesn't stop the others; a dispatch runs the topic chosen with the workflow's `topic` input. Each topic sends to one Buttondown tag, the `tag` in its yaml, which the Congress email on the same issue shares (the edition key starts with the slug, so the two emails never collide); the subject line is its `name` and a short, checked version of the top item, with no date (congress-common `subject.py`).

- Permitting reform in the Federal Register (tag `Permitting reform`): [`config/fr-permitting.yaml`](config/fr-permitting.yaml), [`src/fr_ai/topics/fr_permitting.py`](src/fr_ai/topics/fr_permitting.py), [methods](methods/fr-permitting.md)
- Nuclear energy in the Federal Register (tag `Nuclear energy`): [`config/fr-nuclear.yaml`](config/fr-nuclear.yaml), [`src/fr_ai/topics/fr_nuclear.py`](src/fr_ai/topics/fr_nuclear.py), [methods](methods/fr-nuclear.md)
- Federal workforce in the Federal Register (tag `Federal workforce`): [`config/fr-workforce.yaml`](config/fr-workforce.yaml), [`src/fr_ai/topics/fr_workforce.py`](src/fr_ai/topics/fr_workforce.py), [methods](methods/fr-workforce.md)
- Privacy Act in the Federal Register (tag `Privacy Act`): [`config/fr-privacy.yaml`](config/fr-privacy.yaml), [`src/fr_ai/topics/fr_privacy.py`](src/fr_ai/topics/fr_privacy.py), [methods](methods/fr-privacy.md)
- Paperwork Reduction Act in the Federal Register (tag `Paperwork Reduction Act`): [`config/fr-pra.yaml`](config/fr-pra.yaml), [`src/fr_ai/topics/fr_pra.py`](src/fr_ai/topics/fr_pra.py), [methods](methods/fr-pra.md)
- Transparency, ethics and congressional capacity in the Federal Register (tag `Transparency, ethics and congressional capacity`): [`config/fr-transparency.yaml`](config/fr-transparency.yaml), [`src/fr_ai/topics/fr_transparency.py`](src/fr_ai/topics/fr_transparency.py), [methods](methods/fr-transparency.md)

## Running locally

```bash
pip install -e ".[test]" && pytest
fr-mirror month 2026-11 --dry          # build one month of the mirror without uploading
fr-ai --week 2026-11-16 --mode dry-run # build one week's email; needs ANTHROPIC_API_KEY for the model steps
fr-ai --topic fr-nuclear --week 2026-11-16 --no-llm   # another topic, regex screen only
```

## License

Code: [MIT](LICENSE). Federal Register content is a U.S. government work.
