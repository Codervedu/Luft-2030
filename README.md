# Luft 2030

Which German air quality stations would break the EU's 2030 limits, and how well can we forecast tomorrow's air?

![A map of Germany with 321 calm blue dots under today's NO₂ limit of 40. When the sign switches to the 2030 limit of 20, 66 dots turn orange. Then a forecast for a road in Munich is compared with what was measured.](docs/luft.gif)

**[Open the live page](https://codervedu.github.io/Luft-2030/)**, or run it on your own machine:

```bash
python -m http.server 8000 -d docs    # then open http://localhost:8000
```

Press a limit sign to change the rule. Then pick a day in 2026, read the forecast made the evening before, and reveal what the station measured.

## What we found

**Every station passes today's annual limits. Many would not pass in 2030.** The NO₂ limit drops from 40 to 20 µg/m³, PM10 from 40 to 20 and PM2.5 from 25 to 10. New or stricter daily limits come on top. We applied the 2030 rules to 2025 readings:

| Pollutant | Stations | Above a 2030 limit | Too close to call | Within |
|---|---|---|---|---|
| NO₂ | 321 | 66 | 18 | 237 |
| PM10 | 278 | 7 | 5 | 266 |
| PM2.5 | 262 | 3 | 62 | 197 |

**Live sensors and official numbers disagree on fine dust.** We compared the live readings with Bavaria's final checked averages. NO₂ matched to within 1 µg/m³ at all 41 stations. PM2.5 read too high at all 27, by 1.9 µg/m³ on average. With a limit of 10, that decides the answer, so "too close to call" is the honest label.

**Tomorrow's weather forecast is worth more than a cleverer model.** Six forecasters faced the same 155,814 station hours in 2026:

| Forecaster | Typical miss, µg/m³ | Hours inside its 80% band |
|---|---|---|
| Same as yesterday | 8.6 | no band |
| Average of the past week | 8.2 | no band |
| Boosted trees, readings only | 6.5 | 73% |
| Chronos-3 Small, readings only | 6.5 | 80% |
| Chronos-3 Small + weather forecast | 5.7 | 81% |
| **Boosted trees + weather forecast** | **5.4** | 73% |

- Adding weather cut the trees' error by 1.15 µg/m³ (95% interval 0.98 to 1.34).
- Chronos-3 is a pretrained model that was never trained on these stations by us. Given readings alone, it tied with trees trained on over two years of local data.
- The trees' bands were too narrow. After adjusting each band to its own misses over the previous 60 days, all four models landed on 80%. The page shows the adjusted bands.

**A low average error does not make a good alarm.** 246 station days went above a 2030 daily limit. The best forecaster's central guess flagged only 82 of them, fewer than "same as yesterday" did (115). Warning whenever the top of the band crosses the limit catches 219, at the price of 488 false alarms.

## How it works

**1. Freeze the clock.** Every forecast is made at 20:00 local time for the 24 hours of the next day. The newest reading it may use ends at 19:00. The tests replace everything after that moment with nonsense and check that no input changes.

**2. Use the weather forecast, not the weather.** A common mistake is to feed a model the weather that really happened tomorrow. We went back to the archive for the forecasts NOAA issued at 12:00 UTC the day before. Wind and the height of the mixing layer matter because they decide whether dirty air is blown away or trapped.

**3. Start with simple rules.** "Same as yesterday" costs nothing. A model that cannot beat it is not worth running.

**4. Replay history month by month.** At the start of each month the trees are refitted on the past only, then forecast that month. We chose their settings on 2025, then scored 2026 once.

**5. Predict a range.** The trees learn three numbers per hour: a low, a middle and a high one. The range between low and high should hold the truth 80% of the time, and we check that it does.

**6. Keep the pretrained model honest too.** By default, Chronos-3 shares information between all series in a batch. A batch holding several days would let Monday's forecast see Tuesday's readings. [`luft/foundation.py`](luft/foundation.py) gives it one day at a time.

## Run it yourself

All data needed for the forecasts is in the repository.

```bash
pip install -r requirements.txt
python -m luft.check2030     # the 2030 table
python -m luft.score         # the scoreboard, from the saved forecasts
python -m luft.backtest      # make the tree forecasts again, a few minutes on four cores
python -m luft.export        # rebuild the page's data
python -m pytest
```

Chronos-3 is optional and slow on a CPU. It took about 45 minutes on four cores.

```bash
pip install -r requirements-foundation.txt
python -m luft.foundation
```

To fetch newer data, run `python -m luft.download` with `cities`, `weather` or `germany`, then `python -m luft.clean`.

| Folder | What is inside |
|---|---|
| `luft/` | Download, cleaning, features, models, backtest, scoring and the 2030 check |
| `data/` | Tidy readings, archived weather forecasts and the German station summary |
| `results/` | Saved 2026 forecasts and the scores |
| `docs/` | The page, ready for GitHub Pages |
| `tests/` | Tests, most of them against seeing the future |
| `tools/` | Records the animation at the top |

## Try this next

1. **Add your town.** `data/german_stations.json` lists 333 stations. Add one to `luft/config.py`, download it and see whether the ranking holds.
2. **Build a better alarm.** Predict "will tomorrow break the daily limit?" directly instead of reading it off the hourly forecast. Can you beat 219 caught with 488 false alarms?
3. **Find the source.** Compare the busy road with the quiet station in the same city. How much of the NO₂ on Landshuter Allee is local traffic?

## Limits

- This is not an official assessment. It uses live readings from 2025, a year with unusually dirty air in February and March.
- The German Environment Agency reports [about 39% of stations above the 2030 NO₂ limit and 18% above the PM2.5 one](https://www.umweltbundesamt.de/en/press/pressinformation/german-air-quality-limits-were-met-in-2025). Our NO₂ share is lower (21 to 26%). It probably counts many roadside samplers that send no hourly data, so they are missing here.
- The "too close to call" margins come from Bavaria. Other states may process their live data differently.
- About a tenth of the hours in 2025 are missing from the archive. Days above the limit are counted without filling those gaps, so the true counts can be higher.
- We assume a reading is public within an hour. The archive does not record when it was published.
- The forecasts are a replay. The open archive runs about a month behind.
- Eight stations in four cities are not Germany. Sensor glitches and New Year fireworks are left in.

## Credit

- Readings: German Environment Agency (UBA) and the state measuring networks, via the [OpenAQ archive](https://registry.opendata.aws/openaq/). Reshaped and averaged by us.
- Weather: [NOAA Global Forecast System](https://registry.opendata.aws/noaa-gfs-bdp-pds/).
- Official Bavarian averages: [LfU annual report 2025](https://www.lfu.bayern.de/luft/immissionsmessungen/lufthygienische_berichte/doc/jahreskurzberichte/jk25.pdf).
- Limits: [Directive (EU) 2024/2881](https://eur-lex.europa.eu/eli/dir/2024/2881), as summarised by the [European Environment Agency](https://www.eea.europa.eu/en/analysis/publications/air-quality-status-report-2025/benchmark-analysis-against-the-standards-in-the-revised-directive-eu-2024-2881).
- Pretrained model: [Chronos-3 Small](https://huggingface.co/amazon/chronos-3-small), Apache 2.0.
- Map outline: Natural Earth. Typeface: [Gidole](docs/fonts/OFL.txt), SIL Open Font License.

Code: [MIT](LICENSE).
