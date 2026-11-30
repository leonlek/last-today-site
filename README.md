# Last Today — website

Landing page, Privacy Policy and Support for the Last Today iPhone app, served by GitHub Pages.

- Thai: https://leonlek.github.io/last-today-site/ (privacy/, support/)
- English: https://leonlek.github.io/last-today-site/en/

Edit the bilingual sources in `src/` (elements with class `th` / `en`), then run `python3 build.py`
(needs `rsvg-convert`) and commit the generated pages. Set `APP_STORE_URL` in `src/landing.html` and
`APP_STORE_ID` in `build.py` once the app is live.
