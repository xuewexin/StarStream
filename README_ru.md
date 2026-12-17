<div align="center">

<p align="center">
  <b>Языки:</b><br>
  <a href="README.md">简体中文</a> •
  <a href="README_zh-TW.md">繁體中文</a> •
  <a href="README_en.md">English</a> •
  <a href="README_ja.md">日本語</a> •
  <a href="README_ko.md">한국어</a> •
  <a href="README_fr.md">Français</a> •
  <a href="README_de.md">Deutsch</a> •
  <a href="README_es.md">Español</a> •
  <a href="README_ru.md">Русский</a> •
  <a href="README_pt.md">Português</a>
</p>

<p align="center">
  <img src="docs/images/starstream_logo.png" width="144" alt="StarStream Pro Logo">
</p>

# StarStream Pro — универсальный сниффер и загрузчик медиа

**Расширение для умного обнаружения аудио, видео и файлов в веб‑браузере · промышленный многопоточный десктоп‑клиент · нативное Android‑приложение с аппаратным микшированием**

[![GitHub Release](https://img.shields.io/github/v/release/xuewexin/StarStream?style=flat-square&color=2563eb&label=Release)](https://github.com/xuewexin/StarStream/releases)
[![Stars](https://img.shields.io/github/stars/xuewexin/StarStream?style=flat-square&color=f5c518&label=Stars)](https://github.com/xuewexin/StarStream/stargazers)
[![Downloads](https://img.shields.io/github/downloads/xuewexin/StarStream/total?style=flat-square&color=10b981&label=Downloads)](https://github.com/xuewexin/StarStream/releases)
[![Desktop](https://img.shields.io/badge/Desktop-64bit%20Client-0284c7.svg?style=flat-square)](#)
[![Android](https://img.shields.io/badge/Android-7.0%2B%20APK-10b981.svg?style=flat-square)](#)
[![Extension](https://img.shields.io/badge/Browser%20Extension-Manifest%20V3-7c3aed.svg?style=flat-square)](#)
[![License](https://img.shields.io/badge/License-MIT-0ea5e9.svg?style=flat-square)](LICENSE)

<br>

<p align="center">
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.1/StarStream_v3.4.1_Portable.zip">
    <img src="https://img.shields.io/badge/Портативный_пакет-StarStream_v3.4.1_Portable.zip-2563eb?style=for-the-badge" alt="Скачать портативный пакет">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.1/StarStream.exe">
    <img src="https://img.shields.io/badge/Отдельная_программа-StarStream.exe-059669?style=for-the-badge" alt="Скачать отдельный исполняемый файл">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.1/StarStream_Browser_Extension_v3.4.1.zip">
    <img src="https://img.shields.io/badge/Расширение_сниффер-Extension_v3.4.1.zip-7c3aed?style=for-the-badge" alt="Скачать расширение браузера">
  </a>
  &nbsp;&nbsp;
  <a href="https://github.com/xuewexin/StarStream/releases/download/v3.4.1/StarStream-Android-v3.4.1.apk">
    <img src="https://img.shields.io/badge/Android%20APK-StarStream--Android--v3.4.1.apk-0284c7?style=for-the-badge" alt="Скачать Android APK">
  </a>
</p>

> [!IMPORTANT]
> ### Единый опыт для десктопа, расширения и Android (`v3.4.1`)
> - **Обновление v3.4.1**: Единые светлая и тёмная темы UI на 3 платформах, загрузка и сведение данмаку, предпросмотр с резервным транскодированием FFmpeg в реальном времени, массовый выбор/сброс, объединённая мобильная карточка парсера, загрузка без водяных знаков и улучшенный захват адаптивных потоков.
> - **Расширение‑сниффер (Manifest V3)**: автоматически перехватывает реальные потоки HLS (M3U8), DASH (MPD) и MP4. Встроен **центр правил сайтов и множественных приоритетов**: обучение по заголовкам DOM и расположению потоков, приоритетное закрепление и исключения для целых доменов, двусторонняя синхронизация с десктопом. Также поддерживается выборочное удаление рекламных сегментов M3U8 и плавающая капсула загрузки.
> - **Десктоп‑клиент (PyQt5 + N_m3u8DL-RE + FFmpeg)**: промышленная многопоточная загрузка блоками, бесшовное микширование аудио и видео в MP4, расшифровка AES‑128, полное редактирование задач (переименование, прокси, формат, переключатели токенов, восстановление недостающих сегментов), предварительный просмотр отдельных сегментов M3U8 для удаления рекламы и пошаговое обучение.
> - **Android‑клиент (нативный Kotlin + FFmpegKit)**: минималистичный браузер с режимом инкогнито и несколькими ядрами, поиск по списку загрузок в реальном времени, **универсальный мультимедийный инструментарий** (конвертация и переименование, сканирование 27 форматов на устройстве с сортировкой и метаданными, общие пользовательские пути и сканирование выбранных папок, локальная расшифровка M3U8/сегментов перед объединением и экспорт в галерею), просмотр во время загрузки и предпросмотр во внешнем плеере.

<p align="center">
  <a href="#showcase">Скриншоты</a> •
  <a href="#download">Загрузки</a> •
  <a href="#features">Возможности</a> •
  <a href="#android">Android</a> •
  <a href="#extension">Расширение</a> •
  <a href="#faq">FAQ</a>
</p>

</div>

---

<a id="why"></a>
## 💡 Почему StarStream Pro?

| Распространённая проблема | Решение StarStream Pro |
|---|---|
| Плеер скрывает качество и реальные URL сегментов | Автоматически анализирует Master M3U8 и DASH‑манифесты и показывает качества 4K, 1080P, 720P |
| Раздельные аудио‑ и видеопотоки дают видео без звука | Захватывает и сопоставляет наиболее совместимую аудиодорожку и локально микширует её в стандартный MP4 |
| Утомительный клик по каждой серии или уроку | Сканирование эпизодов и пакетный обход автоматически упорядочивают файлы по сериям и папкам |
| Строгая защита от хотлинка вызывает ошибки 403 | Извлекает `Referer`, `Cookie` и `User-Agent` браузера и согласовывает их с текущим выходом прокси |
| Большое видео медленно предпросматривается на телефоне | Локальный буферный прокси `127.0.0.1` мгновенно читает сохранённые сегменты и поддерживает просмотр во время загрузки |

---

<p align="center">
  <img src="docs/images/hero_banner.png" width="96%" alt="StarStream Pro Hero Banner">
</p>

---

<a id="showcase"></a>
## 📸 Скриншоты интерфейса

### 🖥️ Десктоп

> Единый тёмный интерфейс: центр загрузок, плавающая веб‑капсула, панель расширения, настройки параллелизма, инструментарий FFmpeg и улучшение качества.

<table>
<tr>
<td width="50%" align="center" valign="top">
<b>Главный центр загрузок</b><br>
<sub>Прогресс, скорость и оставшееся время на одном экране; статус движка обновляется в реальном времени</sub><br><br>
<img src="docs/images/showcase_tile_main.png" width="98%" alt="Главный центр загрузок StarStream">
</td>
<td width="50%" align="center" valign="top">
<b>Плавающая веб‑капсула · отправка в один клик</b><br>
<sub>Определяет качество и длительность M3U8; поддерживает скорость, отслеживание прокси и отправку одним кликом</sub><br><br>
<img src="docs/images/showcase_tile_web_capsule.png" width="98%" alt="Плавающая капсула сниффера">
</td>
</tr>
<tr>
<td width="50%" align="center" valign="top">
<b>Панель расширения</b><br>
<sub>Список всех медиапотоков страницы; распознавание зашифрованных сегментов, загрузка и предпросмотр</sub><br><br>
<img src="docs/images/showcase_tile_extension_popup.png" width="98%" alt="Панель расширения сниффера">
</td>
<td width="50%" align="center" valign="top">
<b>Параллелизм и порты</b><br>
<sub>Задачи/потоки, порт прослушивания, автоматическая очистка сегментов и фильтр рекламы в одном месте</sub><br><br>
<img src="docs/images/showcase_tile_scheduler.png" width="98%" alt="Настройки параллелизма и портов">
</td>
</tr>
<tr>
<td width="50%" align="center" valign="top">
<b>Мультимедийный инструментарий FFmpeg</b><br>
<sub>Конвертация, микширование аудио/видео, извлечение звука и бесшовное обрезание</sub><br><br>
<img src="docs/images/showcase_tile_ffmpeg.png" width="98%" alt="Инструментарий FFmpeg">
</td>
<td width="50%" align="center" valign="top">
<b>Глобальные настройки · пути и качество</b><br>
<sub>Папки загрузки/сегментов, определение движка, автоматический ремукс и супер‑разрешение</sub><br><br>
<img src="docs/images/showcase_tile_settings.png" width="98%" alt="Глобальные настройки и улучшение качества">
</td>
</tr>
</table>

### 📱 Android

> Нативный Kotlin‑клиент с минималистичным браузером, списком загрузок в реальном времени и локальным предпросмотром.

<table>
<tr>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_browser.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Минималистичный Android‑браузер">
<b>Минималистичный браузер StarStream</b><br>
<sub>Переключение ядер, обновление идентификатора и чистый вход к медиа</sub>
</td>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_downloads.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Список загрузок Android">
<b>Список загрузок · просмотр во время скачивания</b><br>
<sub>Прогресс, скорость и размер на одном экране</sub>
</td>
<td width="33%" align="center" valign="top">
<img src="docs/images/showcase_android_player.jpg" width="88%" style="display:block;margin:0 auto 14px;" alt="Android‑плеер предпросмотра">
<b>Локальный плеер · онлайн‑предпросмотр</b><br>
<sub>Мгновенное воспроизведение сохранённых сегментов; скорость и полный экран</sub>
</td>
</tr>
</table>

---

<a id="android"></a>
## 📱 Возможности Android

Исходный код Android находится в [android_app/](android_app/), а готовые сборки — в Releases:

- **Браузер с инкогнито и несколькими ядрами**: чистая стартовая страница без рекламы, переключатель приватного режима, пресеты настольных/мобильных ядер и обновление идентификатора одним нажатием. Сворачиваемые папки закладок, постоянная история и восстановление открытых вкладок.
- **Расширенный мультимедийный инструментарий (`ToolboxActivity`)**:
  - **Конвертация + синхронное переименование**: `FFmpegKit` поддерживает MP4/MKV/MOV/TS/FLV/WEBM/AVI/MP3/AAC/FLAC и другие форматы, пользовательские имена и экспорт в галерею.
  - **Сканирование форматов, сортировка и метаданные**: 27 видеоформатов, папки загрузок браузера и локальный кэш; сортировка по времени/имени/размеру, просмотр пути, длительности и разрешения.
  - **Пользовательские пути, сканирование папок и расшифровка/объединение**: общий компонент выбора пути для сканирования и очистки кэша; автоматический поиск `.m3u8` и сегментов, расшифровка AES‑128 перед объединением, переименование и конвертация.
- **Полное управление задачами, поиск и правила**: поиск в реальном времени, просмотр нес скачанных сегментов и ошибок, изменение названия/прокси/формата, глобальные и локальные переключатели токенов и удаления рекламы, восстановление сегментов, правила сайтов и несколько приоритетов видео.
- **Просмотр во время загрузки и гибкая параллельность**: локальный HTTP‑прокси против хотлинка, внешний плеер, пошаговое обучение и выбор папки через SAF.

---

<a id="download"></a>
## 📦 Релизы и загрузки

| Релиз | Компоненты | Для кого | Ссылка |
|---|---|---|---|
| **Полный портативный пакет** | `StarStream.exe` + `N_m3u8DL-RE` + `FFmpeg` + документация | **Рекомендуется пользователям без настроенного окружения**; распаковать и запустить | [StarStream_v3.4.1_Portable.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.1/StarStream_v3.4.1_Portable.zip) |
| **Отдельный десктоп‑файл** | Один исполняемый файл с автоопределением движка | Пользователи с уже установленным `FFmpeg`; запускать в отдельной пустой папке | [StarStream.exe](https://github.com/xuewexin/StarStream/releases/download/v3.4.1/StarStream.exe) |
| **Пакет расширения** | Каталог расширения Manifest V3 | Для работы с десктопом, плавающим сниффингом и пакетной отправкой | [StarStream_Browser_Extension_v3.4.1.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.1/StarStream_Browser_Extension_v3.4.1.zip) |
| **Android APK** | Нативный Kotlin‑пакет с браузером, инструментами и аппаратным микшированием | Мобильный сниффинг, конвертация, просмотр во время загрузки и экспорт в галерею | [StarStream-Android-v3.4.1.apk](https://github.com/xuewexin/StarStream/releases/download/v3.4.1/StarStream-Android-v3.4.1.apk) |

---

<a id="features"></a>
## ⚡ Архитектурные особенности

| Возможность | Реализация |
|---|---|
| **Сетевое перехват всех протоколов** | Глубокая работа с медиаэлементами и асинхронными запросами; зашифрованные HLS‑сегменты, раздельные DASH‑аудио/видео и возобновляемая загрузка больших файлов |
| **Автоматический стандартный MP4** | FFmpeg на десктопе, `FFmpegKit` и нативный запасной движок на Android; бесшовное микширование и выравнивание временных осей |
| **Согласование антихотлинка** | Наследование Referer, Cookie, User‑Agent и прокси‑канала из контекста воспроизведения браузера для снижения ошибок 403 |
| **Необязательное улучшение качества (по умолчанию выкл.)** | Локальная резкость или открытая супер‑разрешение; обработка полностью локальная, без облачных ограничений |
| **Полная открытость** | Исходный код десктопа, расширения и Android доступен публично; нет платных функций, рекламы и принудительной привязки |

---

<a id="extension"></a>
## 🧩 Установка расширения

1. Скачайте и распакуйте [StarStream_Browser_Extension_v3.4.1.zip](https://github.com/xuewexin/StarStream/releases/download/v3.4.1/StarStream_Browser_Extension_v3.4.1.zip) или используйте каталог [m3u8-sniffer-extension/](m3u8-sniffer-extension/) из репозитория.
2. Откройте страницу расширений браузера и включите **режим разработчика**.
3. Нажмите **Загрузить распакованное расширение**, выберите `m3u8-sniffer-extension` и закрепите его на панели инструментов.

---

## 🚀 Сборка из исходников

### Десктоп (Python)

```bash
git clone https://github.com/xuewexin/StarStream.git
cd StarStream
pip install -r requirements.txt
python run_app.py
```

### Android (Gradle)

```bash
cd android_app
gradle assembleDebug --no-daemon
```

---

<a id="faq"></a>
## ❓ FAQ

<details>
<summary><b>1. Почему десктоп‑клиенту нужно расширение браузера?</b></summary>
<p>Расширение в реальном времени определяет реальные медиапотоки, меню эпизодов и учётные данные для антихотлинка. Десктоп отвечает за высококонкурентную загрузку блоками и бесшовное микширование FFmpeg. Они общаются через локальный порт <code>18910</code>; команду можно скопировать из расширения для отдельного запуска движка в терминале.</p>
</details>

<details>
<summary><b>2. Почему для некоторых видео нужен тот же прокси, что и в браузере?</b></summary>
<p>Многие сервисы привязывают доступ к сегментам к исходящему IP веб‑запроса. Автоматическое совпадение прокси браузера выравнивает путь загрузчика и помогает решить ошибки 403 и таймауты сегментов.</p>
</details>

<details>
<summary><b>3. Как обеспечиваются качество и звук на Android?</b></summary>
<p>В приложении есть движки анализа и аппаратного микширования, приоритет отдаётся совместимым AAC‑дорожкам, поддерживаются отдельные HLS‑аудиоманифесты. Во время загрузки большого видео функция «просмотр во время скачивания» позволяет сразу проверить изображение и звук.</p>
</details>

---

## ☕ Поддержать автора

Если **StarStream Pro** сэкономил ваше время, поставьте ⭐ или поддержите автора через Alipay/WeChat Pay:

<p align="center">
  <img src="docs/images/donate_alipay.jpg" width="220" alt="QR‑код Alipay">
  &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
  <img src="docs/images/donate_wechat.jpg" width="220" alt="QR‑код WeChat Pay">
</p>
<p align="center">
  <b>Alipay</b> &nbsp;&nbsp;&nbsp;&nbsp;·&nbsp;&nbsp;&nbsp;&nbsp; <b>WeChat Pay</b>
</p>

---

## ⚖️ Отказ от ответственности

Проект предназначен только для обучения и исследований в области анализа протоколов потокового вещания, многопоточного сетевого планирования и кроссплатформенной UI‑инженерии. Он не предоставляет, не размещает и не распространяет защищённый авторским правом аудио‑ и видеоконтент. Пользователи обязаны соблюдать законы своей страны и региона, уважать права авторов и использовать загрузки только для законного личного резервного копирования и технического тестирования. Коммерческое использование и несанкционированное распространение запрещены; всю юридическую ответственность несёт пользователь.

---

## 📬 Контакты и благодарности

- **Автор**: `xuewexin`
- **Репозиторий**: [github.com/xuewexin/StarStream](https://github.com/xuewexin/StarStream) · [Issues](https://github.com/xuewexin/StarStream/issues)
- **Email**: [2792893068@qq.com](mailto:2792893068@qq.com) / [lepa23216@gmail.com](mailto:lepa23216@gmail.com)
- **Благодарности**: [FFmpeg](https://ffmpeg.org/) и [N_m3u8DL-RE](https://github.com/nilaoda/N_m3u8DL-RE). Проект распространяется под [лицензией MIT](LICENSE).
