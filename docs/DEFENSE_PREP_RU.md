# Подготовка к защите

По заданию, если участник не может объяснить свой код, он получает 0. Прочитайте `src/scraper.py` вместе с этим файлом, запустите тесты и попробуйте изменить код сами (например, лимит записей или паузу).

## Как идёт выполнение

`main` → `scrape_keys` → `check_robots` → `create_driver` → `driver.get` → `collect_records` (`wait_for_page` → `parse_row` → `extract_key` → клик Next) → `driver.quit` → `save_csv`.

## Функции простыми словами

| Функция | Что делает | Что могут спросить |
|---|---|---|
| `check_robots` | Скачивает `robots.txt`; если путь запрещён и нет разрешения, бросает ошибку. 404 значит, что правил нет; другие ошибки передаются дальше | Почему проверка идёт до запуска браузера? Чтобы вообще не обращаться к запрещённой странице |
| `create_driver` | Настраивает Chrome: headless, размер окна, язык, имя проекта в User-Agent, таймаут загрузки | Зачем высокое окно? Taginfo считает число строк по высоте окна: меньше страниц и запросов |
| `extract_key` | Достаёт ключ из ссылки `/keys/addr%3Acity` или `/keys/?key=name.en` и декодирует | Почему не из текста? Сайт заменяет, например, пробел специальным символом |
| `parse_row` | Проверяет число ячеек и колонок, сопоставляет их с полями CSV | Что при пустом значении? `ScraperError` |
| `wait_for_page` | `WebDriverWait` повторяет функцию `page_is_ready`, пока номер страницы не станет нужным | Почему ждём номер? Старые строки остаются на экране во время загрузки |
| `collect_records` | Цикл по страницам: чтение, пропуск повторных ключей, лимит, клик Next | Как нет бесконечного цикла? `for` до `max_pages`, лимит записей, последняя страница, ошибка при повторе |
| `save_csv` | Пишет во временный файл и переименовывает его | Зачем? Сбой не испортит старый CSV |
| `save_screenshot` | Сохраняет снимок; его неудача даёт только warning | Почему не ошибка? Снимок вспомогательный |
| `scrape_keys` | Главная функция: порядок шагов, минимум записей, `finally`, логи, `raise` | Что возвращает? Путь к CSV строкой |
| `parse_arguments` | Читает параметры командной строки | |
| `main` | Настраивает logging, вызывает `scrape_keys`, возвращает 0 или 1 | Почему `basicConfig` здесь? При импорте логи настраивает Airflow |

`SNAPSHOT_SCRIPT` это небольшой JavaScript, который Selenium выполняет в браузере: он возвращает заголовки, ячейки и номер страницы одним действием.

## Понятия

- **JavaScript-rendered website:** сервер отдаёт почти пустой HTML, а данные и элементы добавляет JavaScript уже в браузере.
- **Почему Selenium:** запускает настоящий браузер, выполняет JavaScript, умеет кликать и ждать; преподаватель требует Selenium или Playwright.
- **Почему недостаточно BeautifulSoup:** это парсер HTML. Он не выполняет JavaScript и не кликает. В исходном HTML есть только пустой `div#grid-keys`.
- **WebDriver:** интерфейс управления браузером. Python → ChromeDriver → Chrome.
- **DOM:** дерево элементов страницы в памяти браузера; JavaScript его меняет.
- **CSS Selector:** путь к элементу в стиле CSS: `#grid-keys .dt-next` (кнопка с классом внутри элемента с id).
- **XPath:** другой язык поиска по дереву: `//div[@id="grid-keys"]//div[contains(@class,"dt-next")]`. Мы используем CSS: они здесь короче и достаточны.
- **Explicit Wait:** ожидание конкретного условия с таймаутом (проверка каждые 0,5 с по умолчанию). `time.sleep` ждёт фиксированное время; у нас он нужен только как вежливая пауза между страницами.
- **Pagination:** разбиение таблицы на страницы; переходим кнопкой Next.
- **Headless Mode:** браузер без окна, нужен на сервере и в Docker.
- **Logging:** сообщения с временем и уровнем (INFO, WARNING, ERROR). Пишутся номер страницы и счётчики, а не каждая запись.
- **Обработка ошибок:** ошибка логируется, браузер закрывается в `finally`, исключение передаётся дальше (`raise`).
- **Airflow:** вызывает `scrape_keys` как задачу; исключение означает Failed и Retry.
- **Почему CSV:** простой, читаемый формат; удобно передать на очистку; сырые значения сохраняются как есть.
- **Повторный запуск:** новый `scraped_at`, файл заменяется целиком; при ошибке остаётся старый. Дозаписи нет.

## 25 вопросов и ответов

1. **Why is this website dynamic?** JavaScript requests the data and builds the table in the browser.
2. **Why did you use Selenium?** It runs a real browser, executes JavaScript and can click and wait.
3. **Why is BeautifulSoup not enough?** It cannot execute JavaScript, so the downloaded HTML has no rows.
4. **What is WebDriver?** A standard interface that lets a program control a browser.
5. **What is the DOM?** The tree of page elements that the browser keeps and JavaScript changes.
6. **Which selector finds the table?** `#grid-keys`; cells are `.dt-table .dt-body`.
7. **Is there an HTML `<table>`?** No, it is a CSS grid of `div` elements.
8. **How do you know which column is which?** Headers have a `data-name` attribute; cells have `data-col`.
9. **What is an explicit wait?** Waiting until a condition is true, up to a timeout.
10. **What condition do you wait for?** The toolbar shows the expected page number and rows exist.
11. **What happens on a timeout?** It is logged and `TimeoutException` is raised.
12. **How does pagination work?** We click `.dt-next` and wait for the next page number.
13. **How do you prevent endless pagination?** A page limit, a record limit and a last-page check.
14. **How do you detect a repeated page?** If a page has no key we have not seen, we raise an error.
15. **Why use a set for keys?** Membership checks are fast and it holds unique values.
16. **Why read the page with `execute_script`?** One snapshot is fast and avoids stale elements.
17. **Why take the key from the link?** The visible text changes some characters.
18. **Why are numbers stored as text?** The data is raw; type conversion belongs to cleaning.
19. **What is headless mode?** A browser running without a visible window.
20. **Why `finally`?** To close the browser whether the run succeeds or fails.
21. **Why re-raise exceptions?** So Airflow marks the task failed and retries it.
22. **What happens on a second run?** The CSV is replaced after success; after a failure the old one stays.
23. **How are the tests run without the website?** Mock objects imitate the driver; one optional test uses a local page.
24. **What is robots.txt and what did you find?** A file with the site's rules for automated clients; it disallows `/keys`, so we stop unless the operator permits.
25. **Did you collect live data?** *Отвечайте по факту.* Сейчас: "No. We have tested on synthetic data only, and we need permission first."

На защите отвечайте своими словами. Если спросят об использовании AI, скажите правду: чем он помогал и что вы проверили и изучили сами.
