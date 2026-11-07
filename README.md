# Авто взор

Курсовая работа - Детекция пешеходов и препятствий для системы помощи водителю.

## Сервисы

- MediaMTX - RTSP/HLS для выходного потока `{session_id}_out`
- Детектор - читает файл/RTSP, YOLO, шлёт кадры на server
- Анализатор - по кадрам одной сессии решает, предупреждать ли водителя
- Server - публичное API, история в SQLite
- UI - референсный клиент, не обязательная часть системы

## Как работает

Клиент регистрирует вход: `POST /streams`. Детектор шлёт кадры на server. Server рисует рамки и текст и публикует **выходной поток** в MediaMTX: `{session_id}_out`. Клиент смотрит HLS/RTSP. События: `GET /events?session_id=`. `/preview` только для отладки (один JPEG).

Redis не ставим: для нескольких потоков хватает SQLite и опроса раз в секунду. Redis понадобится, если клиентов станет много и нужен push без опроса.

## Как посмотреть вживую

1. `make start`
2. Откройте http://localhost:8501 (админ)
3. Источник `file`, модель `yolo11n.pt`, загрузите видео из `data/videos`, нажмите Зарегистрировать
4. Ниже выберите сессию: играет выходной поток `{id}_out`, админ видит ещё JSON
5. Тот же поток: `http://localhost:8888/{session_id}_out/index.m3u8` или `rtsp://localhost:8554/{session_id}_out`
6. Ссылку `?session=...` в другой вкладке: экран водителя, только видео

Поток с телефона: публикуйте в `rtsp://<хост>:8554/phone`, в админке источник `stream` и тот же URL.

GPU для детектора (по дефолту CPU): `make build-gpu && make start-gpu` (нужны NVIDIA driver и nvidia-container-toolkit).

## DEBUG режим

Коридор движения и точка низа рамки на выходном кадре: `DEBUG=1` в енвах.

## Диаграммы

- [Архитектура](diagrams/architecture.puml)
- [С4 - контекст](diagrams/c4-context.puml)
- [С4 - контейнеры](diagrams/c4-container.puml)
- [Поток session_id](diagrams/flow.puml)
- [Пайплайн обработки (sequence)](diagrams/sequence.puml)
- [Развёртывание](diagrams/deployment.puml)

## Команда

Мазаник А.В.
Соловей К.А.
