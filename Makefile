# Управление системой. CPU по умолчанию, GPU — отдельной командой с суффиксом -gpu.
#   make build && make start      # CPU
#   make build-gpu && make start-gpu   # детектор с CUDA (нужны nvidia-smi
#                                      # и nvidia-container-toolkit на хосте)
#   make stop / restart / logs / ps / clean

COMPOSE := docker compose -f docker-compose.yml
COMPOSE_GPU := docker compose -f docker-compose.yml -f docker-compose.gpu.yml

.PHONY: help build build-gpu start start-gpu stop restart logs ps clean

help: ## Список команд
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  make %-10s %s\n", $$1, $$2}'

build: ## Собрать образы (CPU)
	$(COMPOSE) build

build-gpu: ## Собрать образы (детектор с CUDA)
	@command -v nvidia-smi >/dev/null || { echo "nvidia-smi не найден — GPU-сборка невозможна"; exit 1; }
	$(COMPOSE_GPU) build

start: ## Поднять систему (CPU)
	$(COMPOSE) up -d --build

start-gpu: ## Поднять систему (детектор с CUDA)
	@command -v nvidia-smi >/dev/null || { echo "nvidia-smi не найден — GPU-запуск невозможен"; exit 1; }
	$(COMPOSE_GPU) up -d --build

stop: ## Остановить систему
	$(COMPOSE) down

restart: stop start ## Перезапуск

logs: ## Логи всех сервисов (Ctrl+C для выхода)
	$(COMPOSE) logs -f

ps: ## Статус контейнеров
	$(COMPOSE) ps

clean: ## Остановить и удалить собранные образы
	$(COMPOSE) down --rmi local
