# Presentation: Data Cleaning (2 slides, about 2 to 2.5 minutes)

## Slide 1: What Was Wrong With the Raw Data and How It Is Cleaned
- Raw CSV: 500 rows, 8 columns, everything is text
- `3 004 434` has an invisible separator (U+202F) -> INTEGER `3004434`
- Wiki `✔` / `-` -> 1 / 0; empty = unknown (NULL)
- Key spelling is never changed (case and spaces matter in OSM)
- Removed, not repaired: duplicates, missing, invalid, negative, `count_all` != nodes + ways + relations
- Removed rows are saved with the reason (`rejected_rows.csv`)

## Slide 2: Data Quality Report (before / after)

| Metric | Before | After |
|---|---|---|
| Records | 500 | 500 (min. 200) |
| Duplicates | 0 | 0 |
| Invalid numeric values | 0 | 0 |
| Missing required values | 0 | 0 |
| Invalid data types | 0 | 0 |

Example row, before -> after: `building | 3 004 434 | ✔` -> `building | 3004434 | 1`
- Fewer than 200 valid rows -> exception, no `cleaned_data.csv`, Airflow does not load
- 48 tests pass (synthetic dirty data + the real file)

## Speech (say it in your own words)

**Slide 1.**
"My part is data cleaning. The scraper gives a CSV where every value is text. For
example, the number of objects for the key building looks like three million,
four hundred thousand, but there is a special invisible space between the
groups of digits, so Python cannot read it as a number. My cleaner removes these
separators and converts the columns to integers. The Wiki column contains a check
mark or a dash, and I convert it to one or zero. If the cell is empty, I keep it
empty, because that means unknown, not no.

One important rule: I never change the OSM keys. In OpenStreetMap, capital
letters and spaces can matter, so I do not lowercase or trim them.

Rows with a problem are removed, not repaired: duplicates, missing numbers, wrong
types, negative numbers, and rows where the total does not equal nodes plus ways
plus relations. I do not know which number is wrong, so I do not guess. These rows
are saved in a separate file with the reason."

**Slide 2.**
"This is the quality report. We had five hundred records before and five hundred
after, with zero problems in every category. The real data was already consistent,
so the main work was the conversion of types. To prove that the cleaner also works
on dirty data, I wrote forty-eight tests with artificial broken rows.

The cleaner also has a safety check: if fewer than two hundred valid rows remain,
it raises an error and does not create the output file. In Airflow this stops the
pipeline, so bad data never reaches the database. Thank you."
