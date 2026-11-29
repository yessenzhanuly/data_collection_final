# Presentation: Web Scraping (2 slides, about 2 to 2.5 minutes)

## Slide 1: Website and Challenge
- OpenStreetMap Taginfo, *Keys* page: statistics for OSM tag keys
- JavaScript-rendered, paginated table made of `div` elements
- 8 fields: key, object/node/way/relation counts, distinct values, wiki, timestamp
- Tool: Selenium + Chrome
- Access rule: robots.txt disallows `/keys`

## Slide 2: How the Scraper Works
- robots.txt check -> Chrome -> wait -> read page -> Next -> CSV
- Explicit waits on the page number
- Stops: record limit, last page, page limit, repeated page
- Errors are logged and passed to Airflow; browser always closed
- Verified locally on synthetic data: 500 records, 6 pages, 41 tests passed

## Speech (say it in your own words)

**Slide 1.**
"My part of the project is web scraping. We selected OpenStreetMap Taginfo, a website
that shows how tags are used in OpenStreetMap. I work with the Keys page. For every
key it shows the number of objects, nodes, ways and relations, the number of
different values, and whether the key has a wiki page. We also add the collection time.

This is a dynamic page. The server first sends an empty container, and JavaScript
then loads the data and builds the table. A simple HTML parser would find no rows,
so I use Selenium, which runs a real Chrome browser.

While analysing the website, I found that its robots.txt file disallows automated
access to this page. My scraper checks this rule before it starts, and it stops
unless permission from the site operator is declared."

**Slide 2.**
"The process has a few steps. The scraper starts Chrome in headless mode and opens
the page. It then uses an explicit wait until the expected page number appears. This
is important, because the old rows stay on the screen while the next page is loading.

It reads all cells of the page at once and takes each key from its link, so the
original spelling is preserved. Then it pauses, clicks the Next button and repeats.
It stops at five hundred records, at the last page, or at a safety limit. A page with
no new keys is treated as an error.

The result is saved to a UTF-8 CSV file without cleaning, because cleaning is the
next stage. All errors are logged and passed to Airflow, so a failed task can be
retried, and the browser is always closed.

I tested the scraper locally with synthetic data. It collected five hundred records
from six pages, and all forty-one tests passed. These are test results, not data
from the live website. Thank you."

**If permission arrives and a live run succeeds:** replace the last paragraph and the
last bullet with your real record count, page count and duration.
