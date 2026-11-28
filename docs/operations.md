# Эксплуатация Taskflow

## Локальный запуск и очистка

```bash
./scripts/bootstrap.sh local
export KUBECONFIG="$PWD/.taskflow/kubeconfig"
kubectl -n argocd get application taskflow-staging
```

Повторный bootstrap использует существующий kind-кластер, секреты и локальную Git-ревизию. Для отдельной лаборатории задай отдельные `TASKFLOW_CLUSTER` и `TASKFLOW_STATE_DIR`. `./scripts/cleanup.sh --yes` удаляет выбранный кластер и его данные. Обычный kubeconfig пользователя отдельный.

Рабочие пароли печатай вне записи экрана.

```bash
kubectl -n argocd get secret argocd-initial-admin-secret \
  -o jsonpath='{.data.password}' | base64 -d; echo
kubectl -n monitoring get secret taskflow-grafana-admin \
  -o jsonpath='{.data.admin-password}' | base64 -d; echo
```

Port-forward для API, Grafana и Argo CD указан в README. Самоподписанный TLS-сертификат Argo CD относится к локальному kind.

### Релиз и откат в лаборатории

После изменения приложения выполни `./scripts/demo-release.sh release`. Следующие команды демонстрируют два разных образа с одинаковым поведением.

```bash
docker build --provenance=false \
  --label org.opencontainers.image.description="Taskflow demo revision 2" -t taskflow:demo-v2 .
./scripts/demo-release.sh release taskflow:demo-v2
./scripts/demo-release.sh rollback
```

Сверь Git SHA и образ Deployment до обновления, после обновления и после отката. Данные лежат в PVC. Откат создаёт Git-коммит, поэтому перед ним в лаборатории должно быть хотя бы два релиза.

## Работа с GitHub

1. Сверь `git remote get-url portfolio`, опубликуй рабочую ветку в GitHub и открой PR в `main`.
2. Проверь lint, test, build и scan, а также JUnit и SBOM. Для автоматического коммита staging правила GitHub должны позволять `GITHUB_TOKEN` записать коммит в main. Если политика запретит запись, настрой одобренный GitOps PR или отдельный GitOps-репозиторий.
3. После merge проверь digest образа GHCR и staging overlay. Для публичного демо пакету нужен публичный доступ. Для приватного пакета подготовь read-only `imagePullSecrets`, а для приватного Git-репозитория - отдельные Argo CD credentials.
4. Запусти `./scripts/bootstrap.sh github` после первого успешного обновления staging digest. Сверь `Synced`, `Healthy` и образ Deployment.

### Production

На целевом кластере подготовь Argo CD, мониторинг с CRD VMRule, namespace `taskflow-production` и PostgreSQL. Укажи DNS-имя БД в overlay. Оно должно совпадать с сертификатом. Добавь Secret `taskflow-db-credentials` с ключами `POSTGRES_USER` и `POSTGRES_PASSWORD`. Overlay использует системное хранилище доверия. Для частного CA смонтируй сертификат в оба контейнера и переопредели `PGSSLROOTCERT` путём к файлу. [Проверка TLS в libpq](https://www.postgresql.org/docs/18/libpq-ssl.html). Пользователь БД должен иметь права на миграции своей схемы.

```bash
image=$(python3 scripts/release_image.py read-staging)
python3 scripts/release_image.py production "$image"
kubectl kustomize gitops/overlays/production
```

Открой PR с production digest. После ревью примени `gitops/argocd/project.yaml` и `gitops/argocd/production.yaml` в целевом кластере. Вручную синхронизируй утверждённый Git SHA и проверь Deployment и readiness реплик.

### GitOps-откат

Возьми предыдущий рабочий digest из Git. Верни его отдельным PR или отмени нужный GitOps-коммит. Проверь образ после Sync. `kubectl rollout undo` не меняет желаемое состояние в Git. Для удаления данных или смены несовместимой схемы подготовь отдельный бэкап и проверку восстановления. Откат образа не вызывает `alembic downgrade`.

## Проверки и диагностика

Установи dev-зависимости в окружение Python 3.12. Для тестов укажи `TEST_DATABASE_URL` отдельной PostgreSQL. Интеграционная часть создаёт и очищает собственную схему.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --require-hashes -r api/requirements-dev.txt
ruff check api scripts infra/demo-git
ruff format --check api scripts infra/demo-git
(cd api && python -m pytest -ra --cov --cov-report=term --cov-report=xml --junitxml=junit.xml)
```

Lock-файлы обновляются этими командами.

```bash
uv pip compile --python-version 3.12 --generate-hashes --no-header --no-annotate \
  api/requirements.in -o api/requirements.txt
uv pip compile --python-version 3.12 --generate-hashes --no-header --no-annotate \
  --constraint api/requirements.txt api/requirements-dev.in -o api/requirements-dev.txt
```

- **Pod и база** - проверь `kubectl -n taskflow-staging get pods,pvc`, логи `api`, `migrate` и StatefulSet.
- **Scrape** - пробрось `svc/vmagent-taskflow-vm 8429:8429` в namespace monitoring и открой `/targets`. Ищи `job="taskflow"` и namespace нужного окружения.
- **Алерты** - пробрось `svc/vmalert-taskflow-vm 8880:8080` в namespace monitoring и открой `/alerts`. Чтобы проверить недоступность на отдельном стенде, задай ноль реплик в демонстрационном Git-источнике. После проверки верни одну реплику через Git.
- **Grafana** - запусти smoke или создай несколько задач, подожди следующий scrape и выбери staging в дашборде. CPU и память берутся из cAdvisor, рестарты - из kube-state-metrics.

## Кадры для портфолио

| Кадр | Что показать |
| --- | --- |
| Actions | Jobs, покрытие, SBOM и digest из реально завершённого запуска |
| Argo CD | `Synced`, `Healthy`, Git SHA и дерево Deployment, StatefulSet, VMRule |
| Grafana | Дашборд после тестового трафика и выбранный namespace |
| Rollback | Ревизии Git и два разных образа до обновления и после него |

В подписи к кадру укажи Git-источник. Убери из кадра окна с паролями и содержимым Secrets.
