# Сообщения, которые нужно отправить сегодня

## 1. Преподавателю

Здравствуйте! Наша команда выбрала https://taginfo.openstreetmap.org/keys.
При подготовке выяснилось, что robots.txt сайта запрещает автоматический доступ
к странице /keys. Мы отправили запрос на разрешение администраторам, но ответ может
не прийти до 1 декабря. Как нам лучше поступить:
(а) сменить сайт, (б) сдать scraper, проверенный на локальной копии, и добавить
данные после получения разрешения, (в) другой вариант?
Кроме того, в PDF с заданием использование AI-инструментов запрещено, а устно вы
разрешили его при условии, что мы понимаем код и защищаем проект сами.
Подтвердите это, пожалуйста, письменно.

## 2. Администраторам Taginfo

Куда писать: на странице https://taginfo.openstreetmap.org/about указаны список
рассылки taginfo-dev (https://lists.openstreetmap.org/listinfo/taginfo-dev,
нужна подписка) и GitHub issues (https://github.com/taginfo/taginfo/issues).

**Subject:** Permission request: small university scraping project on /keys

Hello,

I am a student working on a university project (Data Collection and Preparation).
We would like to collect about 500 rows from https://taginfo.openstreetmap.org/keys
with Selenium. robots.txt disallows this path, so we are asking before doing so.

- Load: one run at most once every 24 hours, one browser, about 5 to 20 table pages,
  at least 3 seconds between pages
- Identification: the User-Agent includes "UniversityDataCollectionProject" and the
  repository address
- Use: educational analysis only, with OSM (ODbL) attribution
- Code: https://github.com/yessenzhanuly/data_collection_final

May we do this? If not, is there a way you would prefer us to get this data?

Thank you,
[Name], [University]
