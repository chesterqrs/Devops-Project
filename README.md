# Taskflow | DevOps Delivery Lab

Taskflow — приложение для управления задачами и практический проект для Junior DevOps / DevOps Internship. Интерфейс создаёт, переключает и удаляет задачи. PostgreSQL сохраняет данные между перезапусками. Платформенная часть показывает, как проверенная сборка попадает в реестр, выкатывается через Argo CD и становится наблюдаемой.

- **Быстрый запуск** — FastAPI, Alembic и PostgreSQL через Compose.
- **Локальная демонстрация** — kind, Argo CD, VictoriaMetrics и Grafana. Git-источник внутри кластера позволяет проверить GitOps до публикации проекта.
- **Перед собеседованием** — [маршрут разбора проекта по файлам](docs/architecture.md#разбор-перед-собеседованием).

## Архитектура

```mermaid
flowchart LR
    Dev["Разработчик"] -->|PR или push| CI["Actions: Ruff, pytest, pip-audit, Trivy"]
    CI -->|проверенный образ из main| Registry["GHCR"]
    CI -->|digest staging| Git["Git: staging / production"]
    Git -->|pull| Argo["Argo CD"]
    Argo -->|auto-sync| Stage["Staging"]
    Argo -->|ручной sync после ревью| Prod["Production"]
    Registry -->|pull по digest| Stage
    Registry -->|тот же digest| Prod
    Stage --> API["FastAPI и Web UI"]
    API <--> DB[("PostgreSQL")]
    API -->|/metrics| Agent["VMAgent"]
    K8s["kubelet / cAdvisor и kube-state-metrics"] --> Agent
    Agent --> VM[("VictoriaMetrics")]
    VM --> Grafana
    VM --> Alert["VMAlert → Alertmanager"]
```

| Инструмент | Роль |
| --- | --- |
| FastAPI, SQLAlchemy, Alembic | HTTP API, транзакции и миграции схемы |
| Docker, Compose, PostgreSQL | Образ приложения, локальное окружение и постоянное хранение |
| GitHub Actions, Ruff, pytest | Управление CI, проверки кода и тесты с PostgreSQL |
| pip-audit, Trivy, CycloneDX | Аудит зависимостей и образа, состав поставки |
| GHCR, Kustomize, Argo CD | Реестр, параметры окружений и pull-based доставка |
| VictoriaMetrics, Grafana, VMAlert | Метрики, дашборд и правила алертинга |

```text
api/                 FastAPI, миграции, зависимости и тесты
.github/workflows/   CI, сканирование, публикация и обновление staging
gitops/              общая конфигурация, overlays и Argo CD Applications
infra/               kind, локальный Git-источник и стек мониторинга
scripts/             bootstrap, релизы, smoke test и очистка
docs/                архитектура, эксплуатация и подготовка к собеседованию
```

## Быстрый запуск через Compose

Нужны Docker Engine с Compose v2+, OpenSSL и Python 3. Выполни команды из корня репозитория.

```bash
test -f .env || (umask 077; printf 'POSTGRES_PASSWORD=%s\nAPP_PORT=8080\n' "$(openssl rand -hex 24)" > .env)
docker compose up -d --build --wait
python3 scripts/smoke.py
```

[Taskflow](http://localhost:8080) · [OpenAPI](http://localhost:8080/docs). API предоставляет `/health`, `/readyz` и `/metrics`. Compose запускает Alembic перед API. Команда `docker compose down` останавливает сервисы и сохраняет именованный том PostgreSQL. При повторном запуске используй тот же `.env`.

## Kubernetes, Argo CD и Grafana

Нужны Ubuntu, Docker, kind v0.33.0, kubectl, совместимый с Kubernetes 1.37, Helm, Git, OpenSSL и Python 3. На первый запуск выдели Docker от 4 vCPU и 8 ГиБ памяти, пока скачиваются публичные образы.

```bash
./scripts/bootstrap.sh local
export KUBECONFIG="$PWD/.taskflow/kubeconfig"
kubectl -n argocd get applications
kubectl -n taskflow-staging port-forward svc/taskflow 8081:8080
```

В другом терминале выполни `python3 scripts/smoke.py http://127.0.0.1:8081`. Bootstrap создаёт отдельный kubeconfig и секреты, устанавливает Argo CD и стек VictoriaMetrics. Он загружает локально собранный образ в kind. Argo CD получает желаемое состояние через Git Smart HTTP внутри кластера.

| Интерфейс | Запуск |
| --- | --- |
| Taskflow | `kubectl -n taskflow-staging port-forward svc/taskflow 8081:8080` → [localhost:8081](http://localhost:8081) |
| Argo CD | `kubectl -n argocd port-forward svc/argocd-server 8443:443` → [localhost:8443](https://localhost:8443) |
| Grafana | `kubectl -n monitoring port-forward svc/taskflow-grafana 3000:80` → [дашборд](http://localhost:3000/d/taskflow-delivery) |

Экспортируй kubeconfig в каждом терминале с kubectl. Оба интерфейса используют пользователя `admin`. Получение паролей, генерация трафика и доступ к алертам описаны в [операциях](docs/operations.md).

## От коммита до релиза

1. **Pull request.** Основные jobs запускают Ruff, рендер манифестов, pytest с PostgreSQL, сборку и сканирование. Порог покрытия — 85%. JUnit, coverage, SBOM и результаты аудита сохраняются в [Actions](https://github.com/chesterqrs/CI-CD-GitHub-Actions/actions).
2. **Push или ручной запуск CI на main.** После gate job публикует проверенный образ в GHCR с тегом на основе Git SHA. Второй job фиксирует digest в staging overlay. Push только с изменениями GitOps пропускает CI, а push от `GITHUB_TOKEN` не начинает новую цепочку.
3. **Staging.** Argo CD обнаруживает Git-ревизию и синхронизирует Deployment. Init-контейнер применяет миграции, readiness открывает трафик.
4. **Production.** Тот же digest продвигается отдельным PR. После ревью оператор выполняет ручную синхронизацию. Production ожидает внешнюю PostgreSQL по TLS.

После первой публикации и настройки доступа из кластера реальный GitHub-источник включается командой `./scripts/bootstrap.sh github`. [Подробности публикации и promotion](docs/operations.md).

### Проверка и rollback

```bash
kubectl -n argocd get application taskflow-staging \
  -o custom-columns=SYNC:.status.sync.status,HEALTH:.status.health.status,REVISION:.status.sync.revision
kubectl -n taskflow-staging get deploy taskflow \
  -o jsonpath='{.spec.template.spec.containers[0].image}{"\n"}'
```

Для отката верни предыдущий digest Git-коммитом. Staging синхронизируется автоматически, production — вручную. В локальной лаборатории эквивалент — `./scripts/demo-release.sh rollback`. Миграции должны оставаться совместимыми с предыдущим образом.

### Диагностика

| Симптом | Где проверить |
| --- | --- |
| Compose ждёт API | `docker compose logs db migrate api` |
| kind сообщает `too many open files` | Лог kube-proxy и лимиты inotify. Закрой лишние тестовые кластеры. [Документация kind](https://kind.sigs.k8s.io/docs/user/known-issues/#pod-errors-due-to-too-many-open-files) |
| Argo CD показывает ComparisonError | Git URL, revision и `kubectl -n argocd logs deploy/argocd-repo-server` |
| Pod застрял в Init или ImagePullBackOff | События Pod, доступ к образу и лог `migrate` |
| Grafana без данных | Выбери окружение, проверь scrape target и создай HTTP-трафик |
| CI не обновил staging | Проверь правила main, доступ пакета GHCR и Git SHA в CI |

## Результаты проверок

| Компонент | Статус | Результат |
| --- | --- | --- |
| Python, pytest, PostgreSQL | PASS | 6 тестов на 3.12, покрытие 92,5% при пороге 85%. CRUD, конкурентные операции и миграции. |
| Docker и Compose | PASS | Чистая сборка, non-root 10001, запуск с новым томом, CRUD, сохранение после перезапуска, health и JSON-логирование. |
| pip-audit и Trivy | PASS | Повторное сканирование после обновления пакетов PAM. 0 находок HIGH/CRITICAL с доступным исправлением. CycloneDX включает 128 компонентов. |
| Ruff, actionlint, Kustomize | PASS | Линт и форматирование, workflow, рендер обоих окружений и мониторинга. Kubernetes принял production overlay в server dry-run. |
| Git Smart HTTP | PASS | Локальные `git ls-remote` и `git clone` вернули ожидаемую ревизию. |
| kind и Argo CD | PASS | Bootstrap из репозитория, staging в состоянии `Synced / Healthy`, smoke test через Service, PVC PostgreSQL привязан. |
| GitOps обновление и rollback | PASS | Argo CD перешёл с `358984f` на `753ff73`, затем на revert `dc0fcb3`. Deployment вернул прежний образ, строка в PostgreSQL сохранилась. |
| VictoriaMetrics, Grafana и VMAlert | PASS | Реальный трафик дал метрики HTTP и 4xx, проверены p95, CPU, память и рестарты. Grafana загрузила семь панелей. Оба правила загружены, алерт недоступности дошёл до Alertmanager при остановке API. |
| GitHub-hosted Actions, GHCR | NOT TESTED | Для удалённой проверки нужно опубликовать ветку, открыть PR и согласовать merge. |
| Production | NOT TESTED | Внешний кластер и БД не разворачивались. |

## Ограничения и развитие

Локальный kind одноузловой, PostgreSQL в staging работает в одном экземпляре, уведомления Alertmanager остаются в лаборатории. Для production нужны внешний PostgreSQL с резервными копиями, TLS, управление доступом и согласованный канал оповещений. Дальнейшие улучшения — тест восстановления из бэкапа, сбор JSON-логов в VictoriaLogs или Loki и отдельная GitOps-ветка для репозитория со строгой защитой main.

[Кадры для портфолио](docs/operations.md#кадры-для-портфолио).
