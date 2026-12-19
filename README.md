<p align="center">
  <img src="docs/images/campusdine-icon.png" width="88" height="88" alt="CampusDine app icon">
</p>

<h1 align="center">CampusDine · RU Menu Getter</h1>

<p align="center">
  Automated university dining hall menu collection for CampusDine.
</p>

<p align="center">
  <a href="https://vicx.dev.br/campusdine/">Official website</a> ·
  <a href="https://apps.apple.com/br/app/campusdine/id6744540822">App Store</a> ·
  <a href="https://play.google.com/store/apps/details?id=com.parmigiani.vicente.campusdine">Google Play</a>
</p>

## How it works

1. GitHub Actions runs the collectors on each university’s schedule.
2. Collectors fetch menus from official sources and publish them to Firebase Realtime Database.
3. CampusDine displays the published menus without requiring an app update.

<p align="center">
  <img src="docs/images/campusdine-preview.png" width="250" alt="CampusDine showing the lunch menu for the Centro and Ecoville dining halls">
  <br>Lunch menu for Centro and Ecoville in CampusDine
</p>

## Production collectors

Each workflow defines the schedule and triggers for its collector.

| University | Entry point | Workflow |
| --- | --- | --- |
| UFPR | [UFPR.rb](UFPR.rb) | [Daily menu update](.github/workflows/daily_menu.yml) |
| UFABC | [UFABC.rb](UFABC.rb) | [Daily menu update](.github/workflows/daily_menu.yml) |
| UTFPR | [UTFPR/main.py](UTFPR/main.py) | [Daily menu update](.github/workflows/daily_menu.yml) |
| UFSC | [collect_weekly_menus.py](RU-AI-GETTER/collect_weekly_menus.py) | [UFSC menu update](.github/workflows/southern_menus.yml) |
| Unicamp | [UNICAMP.rb](UNICAMP.rb) | [Unicamp menu update](.github/workflows/unicamp_menu.yml) |
| UFC | [UFC.py](UFC.py) | [UFC menu update](.github/workflows/ufc_menu.yml) |
| UFV | [UFV.py](UFV.py) | [UFV menu update](.github/workflows/ufv_menu.yml) |
| Unipampa, UFPE, UFES, UFU and UFG | [html_ru.py](html_ru.py) · [sources and dry run](docs/public-html-collectors.md) | [Public HTML RU menus](.github/workflows/public_html_menus.yml) |
| University of Coimbra | [UPCOIMBRA.py](UPCOIMBRA.py) | [UPCoimbra menu update](.github/workflows/upcoimbra_menu.yml) |

[Collection pauses](docs/ufsc-collection-pauses.md) are configured in Firebase
for each dining hall. In-app notices are configured independently. During a
pause, collectors leave published menus intact and skip the affected meals.
Use the dates and times confirmed by the official source.

### Legacy tools

The current workflows leave the [UFRGS container](UFRGS/README.md), the old
archiving scripts [movedata.rb](movedata.rb) and [movedata_today.rb](movedata_today.rb),
the experimental `new/` directory, and the interactive
[RU-AI-GETTER/main.py](RU-AI-GETTER/main.py) unscheduled. Use the weekly UFSC
collector listed above when checking collection pauses.

### Unicamp (Campinas, Limeira, and Piracicaba)

[`UNICAMP.rb`](UNICAMP.rb) reads the official menu pages directly. Its
[workflow](.github/workflows/unicamp_menu.yml) runs on Sundays at noon,
Mondays at 9 and 11 a.m., and Tuesdays and Thursdays at 9 a.m.
(`America/Sao_Paulo`). You can also run it with
`gh workflow run unicamp_menu.yml`. It reuses `BASE_URI` and `SECRET`.

```sh
ruby test_unicamp.rb
ruby UNICAMP.rb --dry-run --campus campinas --output campinas.json
ruby UNICAMP.rb --dry-run --campus regional --output regional.json
# With BASE_URL and FIREBASE_KEY set, write and read back each menu.
ruby UNICAMP.rb --campus campinas
```

Campinas and the regional campuses run in independent jobs. The collector
publishes valid dates, preserves existing menus for failed dates, and returns
an error if any date failed so the failure is visible in GitHub Actions.

In Campinas, when a standard or vegan menu card omits the dining halls, the
collector uses the explicit listing on its paired card for the same date and
meal. It rejects conflicting or unknown listings and pairs where both listings
are missing. The tests include the October 28, 2026 HTML that caused the
original failure.

### UFV (Viçosa)

[`UFV.py`](UFV.py) reads the JSON behind UFV’s public calendar using the
Python 3.11+ standard library.

```sh
# Fetch and validate locally. Use --upload to publish.
python UFV.py --start 2026-10-29 --days 14 --output ufv-menus.json
BASE_URL=https://your-database.firebaseio.com FIREBASE_KEY=... python UFV.py --upload
python -m unittest discover -s tests -p 'test_ufv.py' -v
```

The [UFV workflow](.github/workflows/ufv_menu.yml) runs at 00:00 and 12:00 UTC
and can be triggered manually with `gh workflow run ufv_menu.yml`. It reuses
`BASE_URI` and `SECRET`. Pull requests and development pushes run local tests.
Updates to `main` also publish and verify UFV data, including notices for
dining halls without menus.

The collector fetches 14 days starting from the current date in
`America/Sao_Paulo`. The UFV portal accepts the date over HTTP and returns 403
over HTTPS. The request to the portal contains only the date. Firebase traffic
uses HTTPS exclusively.

The catalog lives at `menus/ufv-vicosa/rus/{ru-i,ru-ii,ru-iii}`. The collector
registers dining halls with meals in the collection period. It also registers
RU I with an empty menu, a maintenance status, and the notice “Fechado para
reforma” (closed for renovation), which directs diners to RU III/Multiuso.
Existing administrator settings and notices are preserved. If RU I resumes
publishing menus, a new catalog entry omits the renovation notice. An
administrator should review any existing notice. [UFV dining hall hours](https://dal.ufv.br/horarios-ru/)

For each date, the collector assigns shared meals only to the dining halls
explicitly listed by the source. Unknown dining halls or meal types stop the
run before any writes.

CampusDine reads daily menus from
`archive/menus/ufv-vicosa/rus/{ru}/menus/{data}`. Each day contains entries for
breakfast, lunch, and dinner (`[café, almoço, jantar]`), a Portuguese `weekday`
and a `timestamp` in seconds. The collector skips unpublished dates. For
published dates, it uses `Sem refeições disponíveis` (no meals available) for
periods without service, including when a known dining hall is absent from
that day’s source. Menu items retain the source’s categories, notes, and
allergen information.

A single atomic update writes the UFV catalog and menus while preserving
existing metadata and records for other universities and dates. The collector
reads back every written menu to verify it. New dining halls are marked
`beta` and `isNew`.

## Data analysis

Run the [analysis workflow](.github/workflows/data_analysis.yml) manually from
GitHub Actions. It uses [data_analysis.py](data_analysis.py) to analyze
archived menus.

## Local development

The [test workflow](.github/workflows/collector_tests.yml) uses Python 3.11 and
Ruby 3.4.1 and lists the dependencies for each suite. The [Gemfile](Gemfile)
lists the Ruby dependencies. The [UFRGS container](UFRGS/README.md) uses Docker.

Collector jobs map the GitHub Actions secrets `BASE_URI` and `SECRET` to the
`BASE_URL` and `FIREBASE_KEY` environment variables. The analysis workflow
uses `SERVICE_ACCOUNT_CREDENTIALS`. See each workflow for its job configuration.

## Contributing

Open an issue to report a problem or submit a pull request with a fix. Test
parser changes against the repository fixtures and use local validation modes
that skip Firebase writes.

UFPR and UFABC run in independent jobs. The UFABC collector retries the
official source a limited number of times and connects directly. Treat a
network failure as a collection error and reserve closure status for confirmed
closures.

The UFPR collector validates the TLS certificate chain, matches each date to
its own table, and verifies each write by reading it back.
See the [UFPR documentation](UFPR/README.md) for the intermediate certificate
source and validation commands.

## License

This repository is licensed under the [MIT License](LICENSE).
