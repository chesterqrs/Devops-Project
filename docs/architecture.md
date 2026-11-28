# Архитектура Taskflow

## API и хранение

Интерфейс использует прежние маршруты `/tasks` и поля `id`, `title`, `completed`. PostgreSQL назначает ID. SQL UPDATE инвертирует `completed` одной транзакцией, сохраняя корректность при одновременных запросах. HTTP 404 возвращается для отсутствующей задачи, 503 - когда база недоступна.

Lifespan FastAPI открывает и закрывает пул. Uvicorn обрабатывает SIGTERM. `/health` проверяет HTTP-процесс, `/readyz` обращается к таблице задач. В Compose миграция запускается отдельным сервисом, в Kubernetes - init-контейнером с тем же образом, что и API. Alembic сериализует конкурирующие миграции через session-level advisory lock. Закрытие непулированного соединения освобождает блокировку.

Настройки БД принимаются через `DATABASE_URL` или набор переменных `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` и `POSTGRES_SSLMODE`. В Kubernetes адрес приходит из ConfigMap и пароль из Secret.

## CI и GitOps

Один архив образа проходит сканирование и затем публикуется. SHA-тег связывает образ с исходниками, а digest в GitOps привязывает Deployment к содержимому. В workflow у PR read-only доступ, publish получает `packages: write`, а обновление staging - `contents: write`. Staging job проверяет актуальность исходников и публикует обычный Git-коммит. Runner не подключается к Kubernetes.

Kustomize хранит общие ресурсы в base и различия в overlays. Staging включает PostgreSQL StatefulSet и PVC. Argo CD сначала дожидается PostgreSQL в sync wave -1, затем выкатывает API. Production использует две реплики API, внешнюю БД с проверкой TLS и ручной Sync. Helm устанавливает сторонний стек мониторинга с CRD и оператором. Argo CD AppProject ограничивает приложения выбранным Git-источником, двумя namespace и конкретными типами Kubernetes-ресурсов.

В local-режиме Argo CD читает отдельный демонстрационный Git-репозиторий по Smart HTTP внутри kind. Образ загружается в kind с тегом на основе Docker image ID. В github-режиме Argo CD читает GitHub, а kubelet загружает образ из GHCR по digest.

## Метрики и логи

API экспортирует счётчик ответов и гистограмму задержки. Шаблон маршрута и ограниченный список методов сдерживают кардинальность. Запросы к `/metrics` не учитываются, а панели трафика исключают пробы. Доступность учитывает `up` от сборщика и `taskflow_ready` от приложения.

VMAgent собирает метрики приложения, CPU и память из kubelet/cAdvisor, рестарты из kube-state-metrics. VMSingle хранит ряды, Grafana автоматически получает datasource и семь панелей. VMAlert проверяет недоступность и долю 5xx. Порог минимального трафика в правиле 5xx снижает шум от одиночных запросов. Структурированные логи идут в stdout и подходят для дальнейшей отправки коллектором.

## Разбор перед собеседованием

Проследи путь одной задачи из интерфейса в PostgreSQL. Затем разберись, как одно изменение исходников попадает в staging.

| Шаг | Что открыть | Что объяснить своими словами |
| --- | --- | --- |
| 1. API и БД | `api/service/main.py`, `api/service/database.py`, `api/migrations/` | Где начинается транзакция, кто выдаёт ID, зачем миграции блокировка и что остаётся после перезапуска. |
| 2. Docker | `Dockerfile`, `.dockerignore`, `compose.yaml` | Порядок `db → migrate → api`, смысл non-root и тома PostgreSQL. |
| 3. CI и аудит | `.github/workflows/ci.yml`, `api/tests/`, `api/requirements*.in` | Как падение теста блокирует релиз, как один архив переходит между jobs и что лежит в SBOM. Файлы `.txt` генерируются из `.in`. |
| 4. Kubernetes | `gitops/base/`, `gitops/overlays/`, `infra/kind.yaml` | Как Service получает готовые Pod, чем отличаются пробы и почему хранилище различается у staging и production. |
| 5. GitOps | `gitops/argocd/`, `scripts/release_image.py`, `scripts/demo-release.sh`, `infra/demo-git/` | Что значат Git SHA, digest и Sync, кто одобряет production и как Git revert возвращает образ. |
| 6. Метрики | `api/service/telemetry.py`, `infra/monitoring/`, `gitops/overlays/staging/alerts.yaml` | Как запрос отражается в счётчике, откуда берётся p95 и почему ID задач исключены из меток. |

Для демонстрации создай задачу, найди метрику запроса и верни прежний образ. Команды собраны в [инструкции по эксплуатации](operations.md).
