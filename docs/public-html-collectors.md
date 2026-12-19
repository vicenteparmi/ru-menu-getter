# Public HTML menu collectors

Run the collector in read-only mode first; this reads official public sources, not Firebase:

```sh
python -m pip install requests beautifulsoup4
python html_ru.py unipampa --start 2026-12-14 --days 6 --output /tmp/unipampa-menus.json
python -m unittest discover -s tests -p 'test_*.py' -v
```

Unipampa requires the system curl with its normal trusted certificates.

Frozen regression examples use December 2026. A live source may rotate to a new week; the collector does not relabel an older week or create menus for uncovered dates. Use the currently published day/week for a live trial.

| Adapter | Confirmed scope | Source |
| --- | --- | --- |
| `unipampa` | Alegrete, Bagé, Dom Pedrito, Itaqui, Jaguarão, Santana do Livramento, São Borja and Uruguaiana | [GURI](https://guri.unipampa.edu.br/run/publico/) |
| `ufpe` | Recife and CAA/Caruaru | [Recife](https://ru.ufpe.br/recife/cardapio/), [CAA](https://ru.ufpe.br/caa/cardapio/) |
| `ufes` | Goiabeiras and Maruípe, only when explicitly named | [Official daily menus](https://restaurante.ufes.br/cardapio) |
| `ufu` | Santa Mônica, Umuarama, Pontal and Monte Carmelo | [PROAE](https://proae.ufu.br/ru) |
| `ufg` | Samambaia and Colemar Natal e Silva, based on the shared Goiânia menu | [PRAE](https://prae.ufg.br/p/46332-cardapio-semanal-dos-restaurantes-universitarios) |

The separate UFC workflow keeps the Fortaleza default and also covers Crateús, Quixadá, Russas and Sobral. For a campus-specific read-only run, use `python UFC.py --campus sobral --start 2026-12-18 --end 2026-12-18`. Itapajé uses a different PDF source and is not part of this workflow.

The shared CLI defaults to Brasilia's current date and checks an eight-day window. Missing dates or meals are never inferred from prior menus. A RU without verified data is not cataloged by this collector. When publishing, the CLI reads per-unit collection pauses first, preserves existing catalog metadata, writes the expected date/unit paths in one atomic update and reads back what changed. A malformed source or invalid pause configuration stops the affected source. Schedule jobs are independent.

Release checklist: verify the same public sources from Actions, compare at least two ordinary teaching weeks and one closed day where available, preview without upload, and check the expected Firebase catalog and archive paths. The default branch schedule and an explicitly opted-in manual run are the only workflow paths that can publish.
