# federal-register

A daily mirror of the whole Federal Register on Hugging Face, and the weekly email "AI safety in the Federal Register".

## Links

- Data: [huggingface.co/datasets/abigailhaddad/federal-register](https://huggingface.co/datasets/abigailhaddad/federal-register) (coverage and completeness checks are in its `checks/` folder)
- Email archive and sign-up: [data-stories.abigailhaddad.com/fr-ai](https://data-stories.abigailhaddad.com/fr-ai/)
- How the email is made: [data-stories.abigailhaddad.com/fr-ai/#how](https://data-stories.abigailhaddad.com/fr-ai/#how)

## How it works

- Mirror: [`src/fr_mirror/`](src/fr_mirror/), run by [`mirror-daily.yml`](.github/workflows/mirror-daily.yml) and [`mirror-backfill.yml`](.github/workflows/mirror-backfill.yml); an independent check against GPO's issue files is [`checks/govinfo_sample.py`](checks/govinfo_sample.py)
- Email: [`src/fr_ai/`](src/fr_ai/), run by [`fr-ai-weekly.yml`](.github/workflows/fr-ai-weekly.yml)
- Keyword screen: [`src/fr_ai/patterns.py`](src/fr_ai/patterns.py)
- Prompts and settings: [`config/fr-ai.yaml`](config/fr-ai.yaml)
- Model check against known positives and negatives: [`src/fr_ai/evaluate.py`](src/fr_ai/evaluate.py), run by [`fr-ai-eval.yml`](.github/workflows/fr-ai-eval.yml)
- Outputs kept in the repo: [`posts/`](posts/) (editions for the site), [`lists/`](lists/) (each edition's full list), [`exploration/`](exploration/) (sampling log)

Real sends happen only when the repository variable `SEND_ENABLED` is `true`.

## Running locally

```bash
pip install -e ".[test]" && pytest
fr-mirror month 2026-11 --dry          # build one month of the mirror without uploading
fr-ai --week 2026-11-16 --mode dry-run # build one week's email; needs ANTHROPIC_API_KEY for the model steps
```

## License

Federal Register content is a U.S. government work. No license file has been added for the code.
