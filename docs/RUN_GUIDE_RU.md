# Инструкция по запуску (Windows 10/11)

## 0. Сначала прочитайте

Источник: https://taginfo.geofabrik.de/asia:kazakhstan/keys. Его `robots.txt` пока не проверен.

- тесты (раздел 5) не обращаются к сайту;
- scraper (раздел 7) сам читает `robots.txt` и останавливается, если доступ запрещён или файл прочитать нельзя;
- если он остановился, используйте официальную базу (раздел 7а). Это не scraping.

## 1. Что установить

1. **Python 3.11 или 3.12** с https://www.python.org/downloads/ (отметьте «Add python.exe to PATH»).
2. **Google Chrome** последней версии.
3. По желанию **VS Code**. Git не нужен.

ChromeDriver вручную скачивать не нужно: Selenium Manager подберёт его сам (при первом запуске нужен интернет).

## 2. Скачать и открыть проект

1. Скачайте архив `data_collection_final.zip` из этого чата и распакуйте.
2. Когда файлы будут на GitHub, их можно скачать так: **Code → Download ZIP**.
3. Откройте папку `data_collection_final` в Проводнике, щёлкните по адресной строке, введите `powershell`, нажмите Enter. Либо в VS Code: **File → Open Folder**, затем **Terminal → New Terminal**.

Все команды выполняются из папки `data_collection_final`.

## 3. Виртуальное окружение

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
```

Если PowerShell запрещает запуск скриптов:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.venv\Scripts\Activate.ps1
```

В начале строки должно появиться `(.venv)`.

## 4. Зависимости

```powershell
python -m pip install -r docs\requirements_participant1.txt
```

## 5. Тесты

Unit tests (без браузера и интернета):

```powershell
python -m pytest tests -v
```

Ожидается: `61 passed, 1 skipped`.

Smoke test с настоящим Chrome на локальной странице с синтетическими данными:

```powershell
$env:RUN_SELENIUM_TESTS="1"
python -m pytest tests -v
Remove-Item Env:RUN_SELENIUM_TESTS
```

Ожидается: `62 passed`. В `cmd` вместо первой строки: `set RUN_SELENIUM_TESTS=1`.

Эти числа получены на Linux. На Windows код ещё не запускался.

## 6. Проверка правил и DOM (вручную, в обычном браузере)

1. Откройте https://taginfo.geofabrik.de/robots.txt и сохраните скриншот. Посмотрите строки `Disallow`.
   Если там есть только `Disallow: /keys` или `/api` без префикса региона, по стандарту они не относятся к `/asia:kazakhstan/...`, и scraper продолжит работу. Намерение владельца при этом неясно: покажите файл преподавателю.
2. Откройте страницу Keys, нажмите **F12 → Console**:

```js
[...document.querySelectorAll('#grid-keys .dt-header')].map(h => h.dataset.name)
document.querySelector('#grid-keys .dt-body[data-row="0"] a').getAttribute('href')
document.querySelector('#grid-keys .dt-page input').value
document.querySelector('#grid-keys .dt-page-max').textContent
document.querySelectorAll('#grid-keys .dt-next').length
```

Ожидается: среди колонок `key, count_all, count_nodes, count_ways, count_relations, in_wiki, values_all`; ссылка вида `/asia:kazakhstan/keys/...`; `"1"`; число страниц; `1`.

## 7. Запуск scraper

Пробный запуск (20 записей):

```powershell
python src\scraper.py --max-records 20 --output data\smoke_test.csv --log-file logs\scraper.log
```

Если `Status: SUCCESS`, полный запуск:

```powershell
python src\scraper.py --screenshot-dir screenshots --log-file logs\scraper.log
```

Чтобы видеть браузер, добавьте `--no-headless`. Если появился `RobotsDisallowedError` или ошибка чтения `robots.txt`, не обходите её: переходите к 7а.

## 7а. Запасной вариант: официальная база

1. Откройте https://taginfo.geofabrik.de/asia:kazakhstan/sources/db в обычном браузере.
2. Нажмите ссылку **taginfo-db.db.bz2** и сохраните файл в «Загрузки». Проверьте дату «Data until».
3. Выполните:

```powershell
python src\export_db.py "$env:USERPROFILE\Downloads\taginfo-db.db.bz2"
```

Число ключей в логе сравните с «Number of distinct keys» на странице.
Саму базу в GitHub не загружайте.

## 8. Проверка CSV

```powershell
python -c "import csv; r=list(csv.DictReader(open('data/raw_data.csv', encoding='utf-8'))); print('rows', len(r)); print('unique keys', len({x['tag_key'] for x in r})); print(list(r[0]))"
Get-Content data\raw_data.csv -Encoding UTF8 -TotalCount 6
```

Scraper работает корректно, если:

- в логе scraper есть строки `Page N of M` (у экспорта их нет) и в конце `Status: SUCCESS`;
- `rows` равно 500, `unique keys` равно `rows`;
- в заголовке 8 колонок из Data Contract;
- несколько строк совпадают с тем, что видно на сайте.

В Excel открывайте через **Data → From Text/CSV → 65001: UTF-8** и **не сохраняйте** файл из Excel: он может изменить значения.

## 9. Частые ошибки

| Ошибка | Что делать |
|---|---|
| `RobotsDisallowedError` | Не обходить; использовать раздел 7а |
| `URLError` или `HTTPError` при чтении `robots.txt` | Проверьте интернет; если файл недоступен, раздел 7а |
| `SessionNotCreatedException ... only supports Chrome version` | Обновите Chrome и `pip install -U "selenium<5"`; удалите старый `chromedriver.exe` из PATH (команда `where.exe chromedriver`) |
| `NoSuchDriverException` | Проверьте интернет, антивирус и прокси; удалите папку `%USERPROFILE%\.cache\selenium` и повторите |
| Chrome не запускается | Установите или обновите Chrome; закройте зависшие `chrome.exe` в Диспетчере задач |
| `TimeoutException` | Проверьте, открывается ли сайт вручную; запустите с `--timeout 90`; не запускайте много раз подряд |
| `Incomplete row` или `Column ... is missing` | Структура сайта изменилась: выполните раздел 6 |
| `ModuleNotFoundError: selenium` | Активируйте `.venv` и повторите раздел 4 |
| `PermissionError` при сохранении | Закройте CSV в Excel |
| CAPTCHA или блокировка | Остановитесь. Не обходите ограничение |

## 10. Загрузка в GitHub через веб-интерфейс

1. Откройте https://github.com/yessenzhanuly/data_collection_final.
2. **Add file → Upload files**.
3. Откройте распакованную папку `data_collection_final`, выделите **её содержимое** (`src`, `tests`, `docs`, `data`, `screenshots`, `.gitignore`) и перетащите в окно GitHub. Перетаскивайте именно мышкой: так сохраняется структура папок.
4. Не загружайте `.venv`, `__pycache__`, `.pytest_cache`, `logs`.
5. Сообщение коммита: `Add web scraping module` → **Commit changes**.
6. README: откройте `README.md`, нажмите значок карандаша, вставьте под заголовком содержимое `docs/README_scraping.md`, сохраните.

Должно получиться:

```text
data_collection_final/
├── README.md
├── .gitignore
├── src/scraper.py
├── src/export_db.py
├── tests/test_scraper.py
├── tests/test_export_db.py
├── data/raw_data.csv        (только настоящий, после запуска)
├── screenshots/.gitkeep
└── docs/
```

Если файл с точкой в начале не перетащился, создайте его через **Add file → Create new file**.

## 11. Что передать команде

- **Participant 2:** `docs/DATA_CONTRACT.md` и позже `data/raw_data.csv`.
- **Participant 4:** `docs/AIRFLOW_INTEGRATION.md` и `docs/requirements_participant1.txt`.
