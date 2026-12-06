# Публикация NL_GISOGD_LenObl

Плагин готов к публикации в GitHub и в официальный репозиторий QGIS Plugins.
Версия — `1.0.0`, лицензия GPL-2.0.

## Что должно быть на GitHub

- публичный репозиторий `https://github.com/DanilNewLayer/NL_GISOGD_LenObl`;
- исходники плагина в корне репозитория;
- `metadata.txt` с рабочими `homepage`, `repository`, `tracker`;
- `README.md` с английским описанием;
- `LICENSE`, `CHANGELOG.md`, `icon.png` (64×64);
- тег `v1.0.0` и GitHub Release с ZIP.

`metadata.txt` уже ссылается на `DanilNewLayer/NL_GISOGD_LenObl`. Если
репозиторий будет называться иначе — поправьте три ссылки.

## 1. Первичная публикация на GitHub

```powershell
cd "C:\Users\62209\OneDrive\Documents\deepseek-harness\default-workspace\NL_GISOGD_LenObl"

git init -b main
git add .
git commit -m "NL_GISOGD_LenObl 1.0.0"
git remote add origin https://github.com/DanilNewLayer/NL_GISOGD_LenObl.git
git push -u origin main
git tag v1.0.0
git push origin v1.0.0
```

Тег `v1.0.0` запускает `.github/workflows/release.yml`: он проверит
`metadata.txt`, соберёт `NL_GISOGD_LenObl.zip`, проверит структуру и
приложит файл к Release.

## 2. Локальная сборка ZIP

ZIP для QGIS должен содержать одну верхнюю папку `NL_GISOGD_LenObl`
с `metadata.txt`, `__init__.py` и `icon.png` внутри.

```powershell
cd "C:\Users\62209\OneDrive\Documents\deepseek-harness\default-workspace"

$stage = Join-Path $env:TEMP "NL_GISOGD_LenObl"
if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
New-Item -ItemType Directory -Path $stage | Out-Null
Get-ChildItem "NL_GISOGD_LenObl" -Force | Where-Object {
    $_.Name -notin @(".git", ".github", ".gitignore", ".gitattributes",
                     "__pycache__", "build", "dist")
} | ForEach-Object {
    Copy-Item $_.FullName -Destination $stage -Recurse -Force
}
Compress-Archive -Path $stage -DestinationPath "NL_GISOGD_LenObl.zip" -Force

python "NL_GISOGD_LenObl\.github\scripts\validate_plugin.py" `
    --zip "NL_GISOGD_LenObl.zip" --expected-version "1.0.0"
```

Проверка не должна находить `__pycache__`, `.pyc`, `.git`, `.zip`,
а `icon.png` должен быть 64×64.

## 3. Загрузка в QGIS Plugins

1. Откройте <https://plugins.qgis.org/plugins/add/>.
2. Войдите в аккаунт QGIS Plugins.
3. Загрузите **`NL_GISOGD_LenObl.zip`** (без версии в имени).
4. Проверьте, что описание, автор и версия подтянулись из `metadata.txt`.
5. Дождитесь письма о результатах автоматической проверки.

## 4. Безопасность (обязательно)

Официальный репозиторий QGIS запускает **блокирующие** проверки
[Bandit](https://bandit.readthedocs.io/) и
[detect-secrets](https://github.com/Yelp/detect-secrets): находки уровня
CRITICAL блокируют плагин до загрузки исправленной версии.

Плагин к этому подготовлен:

- **никаких учётных данных в коде** — открытая учётная запись GeoServer
  получается во время работы из публичного каталога портала
  (`credentials.py`). Зашитый в код пароль блокировал бы публикацию;
- нет `eval`, `exec`, `subprocess`, `os.system`;
- `requests` вызывается с `timeout` и с проверкой TLS (`verify=True`);
- в каталоге слоёв нет UUID и прочих hex-строк, похожих на секреты.

Проверить локально (если установлены инструменты):

```powershell
pip install detect-secrets bandit
detect-secrets scan --all-files . > .secrets.baseline
bandit -r . -x .github,build
```

Если detect-secrets всё же найдёт ложное срабатывание, его можно подавить
файлом `.secrets.baseline` в ZIP — QGIS поддерживает
[config-файлы](https://plugins.qgis.org/docs/security-scanning/config-files).

## 5. Чек-лист перед отправкой

- [ ] Создан публичный GitHub-репозиторий и запушен `main`.
- [ ] Запушен тег `v1.0.0`, Release содержит `NL_GISOGD_LenObl.zip`.
- [ ] `metadata.txt`: `version=1.0.0`, `qgisMinimumVersion=3.22`.
- [ ] `icon.png` — 64×64 PNG.
- [ ] В ZIP нет `.git`, `.github`, `__pycache__`, `.pyc`, `.zip`.
- [ ] ZIP меньше 25 МБ.
- [ ] В коде нет учётных данных, ключей и токенов.
- [ ] Плагин открывается: **Модули → Модули newlayer.ru → Слои ГИСОГД ЛО**.
- [ ] Растровые и векторные слои загружаются, поля атрибутов — латиницей.

## 6. Следующие версии

1. Поднимите `version` в `metadata.txt`.
2. Допишите раздел в `CHANGELOG.md`.
3. Проверьте пакет:
   `python .github/scripts/validate_plugin.py --expected-version X.Y.Z`.
4. Соберите ZIP и отправьте в QGIS Plugins.
5. Поставьте тег `vX.Y.Z` и запушьте — GitHub Actions соберёт релиз.
